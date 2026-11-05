package roles

import (
	"context"
	"fmt"
	"log/slog"
	"net/http"
	"strconv"
	"sync/atomic"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/prometheus/client_golang/prometheus"
	"github.com/redis/go-redis/v9"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/propagation"

	"pager/sut/internal/config"
	"pager/sut/internal/flags"
	"pager/sut/internal/httpx"
	"pager/sut/internal/release"
)

var leakCounter atomic.Int64

// priceOrder computes the order total. Two defects live here: the v1.4.0
// overflow guard regression and the new_pricing flag's missing rule table.
func priceOrder(cfg config.Config, fl *flags.Store, productID int64, qty int, unit int64) (int64, error) {
	if fl.Enabled(flags.NewPricing) && productID%4 == 0 {
		return 0, fmt.Errorf("new_pricing: no tier rule for product %d", productID)
	}
	if release.Has(cfg.Role, cfg.Version, release.PricingOverflow) && qty > 1 {
		// Regression: the bulk-discount refactor compares against a limit in
		// the wrong unit, so every multi-quantity order "overflows".
		return 0, fmt.Errorf("pricing: computed total %d exceeds int32 limit for qty %d", unit*int64(qty)*1_000_000, qty)
	}
	return unit * int64(qty), nil
}

// OrderEventsStream is the queue between orders and worker.
const OrderEventsStream = "order-events"

type order struct {
	ID         int64     `json:"id"`
	ProductID  int64     `json:"product_id"`
	Qty        int       `json:"qty"`
	Status     string    `json:"status"`
	TotalCents int64     `json:"total_cents"`
	CreatedAt  time.Time `json:"created_at"`
}

func setupOrders(ctx context.Context, a *App) error {
	db, err := a.postgres(ctx)
	if err != nil {
		return err
	}
	rdb, err := a.redis()
	if err != nil {
		return err
	}
	fl := a.flagStore(ctx, db)
	inv := a.client("inventory", a.Cfg.InventoryURL)
	pay := a.client("payments", a.Cfg.PaymentsURL)
	publishFailures := a.M.Factory.NewCounter(prometheus.CounterOpts{
		Name: "queue_publish_failures_total", Help: "Failed XADDs to the order-events stream.",
	})

	a.Mux.HandleFunc("POST /orders", func(w http.ResponseWriter, r *http.Request) {
		var in struct {
			UserID    int64 `json:"user_id"`
			ProductID int64 `json:"product_id"`
			Qty       int   `json:"qty"`
		}
		if !httpx.ReadJSON(w, r, &in) {
			return
		}
		if in.Qty < 1 || in.Qty > 10 {
			httpx.WriteError(w, http.StatusBadRequest, "qty must be 1..10")
			return
		}
		rctx := r.Context()
		stock := map[string]any{"product_id": in.ProductID, "qty": in.Qty}

		var res struct {
			UnitPriceCents int64 `json:"unit_price_cents"`
		}
		if err := inv.Do(rctx, http.MethodPost, "/reserve", nil, stock, &res); err != nil {
			httpx.WriteUpstreamError(w, r, "inventory", err)
			return
		}
		total, perr := priceOrder(a.Cfg, fl, in.ProductID, in.Qty, res.UnitPriceCents)
		if perr != nil {
			cctx := context.WithoutCancel(rctx)
			if err := inv.Do(cctx, http.MethodPost, "/release", nil, stock, nil); err != nil {
				slog.ErrorContext(cctx, "release after pricing failure failed", "error", err.Error())
			}
			slog.ErrorContext(rctx, "pricing failed", "error", perr.Error(), "product_id", in.ProductID, "qty", in.Qty)
			httpx.WriteError(w, http.StatusInternalServerError, "pricing failed")
			return
		}

		// compensate undoes the reservation if anything after it fails. It
		// must run even if the client has gone away.
		compensate := func(orderID int64) {
			cctx := context.WithoutCancel(rctx)
			if err := inv.Do(cctx, http.MethodPost, "/release", nil, stock, nil); err != nil {
				slog.ErrorContext(cctx, "release after failure failed", "error", err.Error())
			}
			if orderID > 0 {
				if _, err := db.Exec(cctx, `UPDATE shop.orders SET status = 'failed' WHERE id = $1`, orderID); err != nil {
					slog.ErrorContext(cctx, "mark order failed failed", "error", err.Error())
				}
			}
		}

		var orderID int64
		if err := db.QueryRow(rctx, `
			INSERT INTO shop.orders (user_id, product_id, qty, status, total_cents)
			VALUES ($1, $2, $3, 'pending', $4) RETURNING id`,
			in.UserID, in.ProductID, in.Qty, total).Scan(&orderID); err != nil {
			slog.ErrorContext(rctx, "order insert failed", "error", err.Error())
			compensate(0)
			httpx.WriteError(w, http.StatusInternalServerError, "order insert failed")
			return
		}

		charge := map[string]any{
			"order_id": orderID, "amount_cents": total,
			"idempotency_key": fmt.Sprintf("order-%d", orderID),
		}
		if err := pay.Do(rctx, http.MethodPost, "/charge", nil, charge, nil); err != nil {
			compensate(orderID)
			httpx.WriteUpstreamError(w, r, "payments", err)
			return
		}
		if _, err := db.Exec(rctx, `UPDATE shop.orders SET status = 'paid' WHERE id = $1`, orderID); err != nil {
			slog.ErrorContext(rctx, "order status update failed", "error", err.Error(), "order_id", orderID)
			httpx.WriteError(w, http.StatusInternalServerError, "order update failed")
			return
		}

		// Publish with trace context so the worker's span joins this trace.
		fields := map[string]any{"type": "order.placed",
			"order_id": orderID, "user_id": in.UserID}
		carrier := propagation.MapCarrier{}
		otel.GetTextMapPropagator().Inject(rctx, carrier)
		for k, v := range carrier {
			fields[k] = v
		}
		if err := rdb.XAdd(rctx, &redis.XAddArgs{
			Stream: OrderEventsStream, MaxLen: 10000, Approx: true, Values: fields,
		}).Err(); err != nil {
			// The order is paid; losing the notification is degraded, not fatal.
			publishFailures.Inc()
			slog.ErrorContext(rctx, "publish order.placed failed", "error", err.Error(), "order_id", orderID)
		}
		slog.InfoContext(rctx, "order placed", "order_id", orderID, "user_id", in.UserID,
			"product_id", in.ProductID, "qty", in.Qty, "total_cents", total)
		httpx.WriteJSON(w, http.StatusCreated, map[string]any{"order_id": orderID, "total_cents": total})
	})

	a.Mux.HandleFunc("GET /orders", func(w http.ResponseWriter, r *http.Request) {
		uid, err := strconv.ParseInt(r.URL.Query().Get("user_id"), 10, 64)
		if err != nil {
			httpx.WriteError(w, http.StatusBadRequest, "user_id required")
			return
		}
		if release.Has(a.Cfg.Role, a.Cfg.Version, release.ConnLeak) && leakCounter.Add(1)%3 == 0 {
			// v1.5.0 regression: the "recent orders" prefetch acquires a
			// connection and the error path forgets to release it.
			if c, err := db.Acquire(r.Context()); err == nil {
				_ = c // never released
			}
		}
		rows, err := db.Query(r.Context(), `
			SELECT id, product_id, qty, status, total_cents, created_at
			FROM shop.orders WHERE user_id = $1
			ORDER BY created_at DESC LIMIT 20`, uid)
		if err != nil {
			slog.ErrorContext(r.Context(), "orders query failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "orders query failed")
			return
		}
		os, err := pgx.CollectRows(rows, pgx.RowToStructByPos[order])
		if err != nil {
			slog.ErrorContext(r.Context(), "orders scan failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "orders query failed")
			return
		}
		if os == nil {
			os = []order{}
		}
		// Pagination total for the history page. Cheap with orders_user_id_idx,
		// a second seq scan without it.
		var total int64
		if err := db.QueryRow(r.Context(),
			`SELECT count(*) FROM shop.orders WHERE user_id = $1`, uid).Scan(&total); err != nil {
			slog.ErrorContext(r.Context(), "orders count failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "orders query failed")
			return
		}
		w.Header().Set("X-Total-Count", strconv.FormatInt(total, 10))
		httpx.WriteJSON(w, http.StatusOK, os)
	})
	return nil
}
