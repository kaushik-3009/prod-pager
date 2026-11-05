package roles

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/prometheus/client_golang/prometheus"
	"github.com/redis/go-redis/v9"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/trace"

	"pager/sut/internal/release"
)

const (
	workerGroup    = "workers"
	reclaimIdle    = 30 * time.Second // pending this long → redeliver
	reclaimEvery   = 10 * time.Second
	queueStatEvery = 5 * time.Second
)

// orderEvent is the parsed queue payload.
type orderEvent struct {
	OrderID  int64
	UserID   int64
	HasItems bool
	Items    []lineItem
}

type lineItem struct {
	SKU string `json:"sku"`
	Qty int    `json:"qty"`
}

// parseOrderEvent validates a stream message. Malformed messages return an
// error and are left pending (no DLQ by default), which is what makes a
// poison message keep coming back.
func parseOrderEvent(v map[string]any) (orderEvent, error) {
	if t, _ := v["type"].(string); t != "order.placed" {
		return orderEvent{}, fmt.Errorf("unknown event type %q", v["type"])
	}
	num := func(k string) (int64, error) {
		s, ok := v[k].(string)
		if !ok {
			return 0, fmt.Errorf("field %s missing", k)
		}
		return strconv.ParseInt(s, 10, 64)
	}
	oid, err := num("order_id")
	if err != nil {
		return orderEvent{}, err
	}
	uid, err := num("user_id")
	if err != nil {
		return orderEvent{}, err
	}
	ev := orderEvent{OrderID: oid, UserID: uid}
	// Optional line items (sent by the legacy importer, not by orders).
	if raw, ok := v["items"].(string); ok {
		ev.HasItems = true
		if err := json.Unmarshal([]byte(raw), &ev.Items); err != nil {
			return orderEvent{}, fmt.Errorf("items: %w", err)
		}
	}
	return ev, nil
}

// spoolWriter appends one audit line per delivered notification.
type spoolWriter struct {
	dir string
	mu  sync.Mutex
}

func (s *spoolWriter) write(msgID string, ev orderEvent) error {
	if s.dir == "" {
		return nil
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	name := filepath.Join(s.dir, "audit-"+time.Now().UTC().Format("20060102")+".log")
	f, err := os.OpenFile(name, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600) //nolint:gosec // dir is operator config, name is fixed-format
	if err != nil {
		return err
	}
	_, werr := fmt.Fprintf(f, "%s\t%s\torder=%d\tuser=%d\n", time.Now().UTC().Format(time.RFC3339Nano), msgID, ev.OrderID, ev.UserID)
	cerr := f.Close()
	if werr != nil {
		return werr
	}
	return cerr
}

func setupWorker(ctx context.Context, a *App) error {
	rdb, err := a.redis()
	if err != nil {
		return err
	}
	notif := a.client("notifications", a.Cfg.NotificationsURL)
	f := a.M.Factory
	processed := f.NewCounterVec(prometheus.CounterOpts{
		Name: "worker_messages_total", Help: "Messages handled by result (ok, error, invalid).",
	}, []string{"result"})
	duration := f.NewHistogram(prometheus.HistogramOpts{
		Name: "worker_message_duration_seconds", Help: "Per-message processing time.",
		Buckets: []float64{.01, .05, .1, .25, .5, 1, 2.5, 5},
	})
	pending := f.NewGauge(prometheus.GaugeOpts{
		Name: "queue_pending_messages", Help: "Delivered but unacknowledged messages in the consumer group.",
	})
	lag := f.NewGauge(prometheus.GaugeOpts{
		Name: "queue_consumer_lag", Help: "Messages not yet delivered to the consumer group.",
	})
	oldest := f.NewGauge(prometheus.GaugeOpts{
		Name: "queue_oldest_pending_age_seconds", Help: "Age of the oldest pending message.",
	})

	consumer, _ := os.Hostname()
	tracer := otel.Tracer("worker")
	spool := &spoolWriter{dir: a.Cfg.SpoolDir}
	stall := release.Has(a.Cfg.Role, a.Cfg.Version, release.StallAfterBatch)
	var (
		batchMu    sync.Mutex
		processedN int
	)
	// flushBatch is the v1.3.0 batching refactor; it is called with batchMu
	// held and locks it again, so the consumer deadlocks on the first flush.
	flushBatch := func() {
		batchMu.Lock()
		defer batchMu.Unlock()
	}

	handle := func(ctx context.Context, msg redis.XMessage) {
		carrier := propagation.MapCarrier{}
		for _, k := range []string{"traceparent", "tracestate"} {
			if s, ok := msg.Values[k].(string); ok {
				carrier[k] = s
			}
		}
		pctx := otel.GetTextMapPropagator().Extract(ctx, carrier)
		mctx, span := tracer.Start(pctx, "process order.placed",
			trace.WithSpanKind(trace.SpanKindConsumer),
			trace.WithAttributes(attribute.String("messaging.message.id", msg.ID)))
		defer span.End()
		start := time.Now()
		defer func() { duration.Observe(time.Since(start).Seconds()) }()

		ev, err := parseOrderEvent(msg.Values)
		if err != nil {
			processed.WithLabelValues("invalid").Inc()
			span.SetStatus(codes.Error, err.Error())
			slog.ErrorContext(mctx, "invalid message", "message_id", msg.ID, "error", err.Error())
			return
		}
		if ev.HasItems {
			slog.DebugContext(mctx, "order has line items", "first_sku", ev.Items[0].SKU, "n", len(ev.Items))
		}
		req := map[string]any{"order_id": ev.OrderID, "user_id": ev.UserID}
		if err := notif.Do(mctx, http.MethodPost, "/notify", nil, req, nil); err != nil {
			processed.WithLabelValues("error").Inc()
			span.SetStatus(codes.Error, err.Error())
			slog.ErrorContext(mctx, "notify failed", "message_id", msg.ID, "order_id", ev.OrderID, "error", err.Error())
			return // left pending; reclaimed later
		}
		if err := spool.write(msg.ID, ev); err != nil {
			processed.WithLabelValues("error").Inc()
			span.SetStatus(codes.Error, err.Error())
			slog.ErrorContext(mctx, "write audit spool failed", "message_id", msg.ID, "error", err.Error())
			return // left pending; reclaimed later
		}
		if err := rdb.XAck(mctx, OrderEventsStream, workerGroup, msg.ID).Err(); err != nil {
			slog.ErrorContext(mctx, "ack failed", "message_id", msg.ID, "error", err.Error())
		}
		processed.WithLabelValues("ok").Inc()
		if stall {
			batchMu.Lock()
			processedN++
			if processedN%50 == 0 {
				flushBatch()
			}
			batchMu.Unlock()
		}
		slog.InfoContext(mctx, "notification sent", "message_id", msg.ID, "order_id", ev.OrderID)
	}

	go func() {
		backoff := func() {
			select {
			case <-ctx.Done():
			case <-time.After(time.Second):
			}
		}
		for ctx.Err() == nil {
			err := rdb.XGroupCreateMkStream(ctx, OrderEventsStream, workerGroup, "$").Err()
			if err == nil || strings.Contains(err.Error(), "BUSYGROUP") {
				break
			}
			slog.WarnContext(ctx, "create consumer group failed; retrying", "error", err.Error())
			backoff()
		}
		// Replay this consumer's own pending entries once after (re)start.
		replayFrom := "0"
		for ctx.Err() == nil {
			res, err := rdb.XReadGroup(ctx, &redis.XReadGroupArgs{
				Group: workerGroup, Consumer: consumer,
				Streams: []string{OrderEventsStream, replayFrom}, Count: 10,
			}).Result()
			if err != nil || len(res) == 0 || len(res[0].Messages) == 0 {
				break
			}
			for _, m := range res[0].Messages {
				handle(ctx, m)
				replayFrom = m.ID
			}
		}
		lastReclaim := time.Now()
		for ctx.Err() == nil {
			if time.Since(lastReclaim) > reclaimEvery {
				lastReclaim = time.Now()
				msgs, _, err := rdb.XAutoClaim(ctx, &redis.XAutoClaimArgs{
					Stream: OrderEventsStream, Group: workerGroup, Consumer: consumer,
					MinIdle: reclaimIdle, Start: "0-0", Count: 10,
				}).Result()
				if err != nil && !errors.Is(err, redis.Nil) {
					slog.WarnContext(ctx, "reclaim failed", "error", err.Error())
				}
				for _, m := range msgs {
					handle(ctx, m)
				}
			}
			streams, err := rdb.XReadGroup(ctx, &redis.XReadGroupArgs{
				Group: workerGroup, Consumer: consumer,
				Streams: []string{OrderEventsStream, ">"}, Count: 10, Block: 2 * time.Second,
			}).Result()
			if errors.Is(err, redis.Nil) {
				continue
			}
			if err != nil {
				if ctx.Err() == nil {
					slog.ErrorContext(ctx, "read from queue failed", "error", err.Error())
					backoff()
				}
				continue
			}
			for _, s := range streams {
				for _, m := range s.Messages {
					handle(ctx, m)
				}
			}
		}
	}()

	go func() {
		t := time.NewTicker(queueStatEvery)
		defer t.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-t.C:
			}
			groups, err := rdb.XInfoGroups(ctx, OrderEventsStream).Result()
			if err != nil {
				continue
			}
			for _, g := range groups {
				if g.Name == workerGroup {
					pending.Set(float64(g.Pending))
					lag.Set(float64(g.Lag))
				}
			}
			ext, err := rdb.XPendingExt(ctx, &redis.XPendingExtArgs{
				Stream: OrderEventsStream, Group: workerGroup, Start: "-", End: "+", Count: 1,
			}).Result()
			if err == nil && len(ext) > 0 {
				oldest.Set(ext[0].Idle.Seconds())
			} else if err == nil {
				oldest.Set(0)
			}
		}
	}()
	return nil
}
