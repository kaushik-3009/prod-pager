package roles

import (
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"math/rand/v2"
	"net/http"
	"sync"
	"sync/atomic"
	"time"

	"pager/sut/internal/httpx"
)

// setupNotifications sends order emails through the provider.
func setupNotifications(_ context.Context, a *App) error {
	psp := a.client("provider", a.Cfg.ProviderURL)
	a.Mux.HandleFunc("POST /notify", func(w http.ResponseWriter, r *http.Request) {
		var in struct {
			OrderID int64 `json:"order_id"`
			UserID  int64 `json:"user_id"`
		}
		if !httpx.ReadJSON(w, r, &in) {
			return
		}
		msg := map[string]any{
			"to":      fmt.Sprintf("user%d@example.test", in.UserID),
			"subject": fmt.Sprintf("Order %d confirmed", in.OrderID),
		}
		if err := psp.Do(r.Context(), http.MethodPost, "/v1/email", nil, msg, nil); err != nil {
			httpx.WriteUpstreamError(w, r, "provider", err)
			return
		}
		w.WriteHeader(http.StatusAccepted)
	})
	return nil
}

// setupProvider is the fake third party (payment processor + email API).
// Latency is PROVIDER_LATENCY_MS scaled by a uniform [0.5, 1.5) jitter.
func setupProvider(_ context.Context, a *App) error {
	var seq atomic.Int64
	delay := func(r *http.Request) bool {
		d := time.Duration(float64(a.Cfg.ProviderLatency) * (0.5 + rand.Float64()))
		select {
		case <-r.Context().Done():
			return false
		case <-time.After(d):
			return true
		}
	}
	a.Mux.HandleFunc("POST /v1/charges", func(w http.ResponseWriter, r *http.Request) {
		if !delay(r) {
			return
		}
		httpx.WriteJSON(w, http.StatusOK, map[string]any{
			"id": fmt.Sprintf("ch_%d", seq.Add(1)), "status": "succeeded"})
	})
	a.Mux.HandleFunc("POST /v1/email", func(w http.ResponseWriter, r *http.Request) {
		if !delay(r) {
			return
		}
		httpx.WriteJSON(w, http.StatusAccepted, map[string]any{"id": fmt.Sprintf("em_%d", seq.Add(1))})
	})
	return nil
}

// setupAlertSink records Alertmanager webhooks in memory. It stands in for
// the agent's webhook until Milestone 3 and is the oracle for alert tests.
func setupAlertSink(_ context.Context, a *App) error {
	const maxKept = 2000
	var (
		mu   sync.Mutex
		kept []json.RawMessage
	)
	a.Mux.HandleFunc("POST /webhook", func(w http.ResponseWriter, r *http.Request) {
		var payload struct {
			Status string `json:"status"`
			Alerts []struct {
				Status string            `json:"status"`
				Labels map[string]string `json:"labels"`
			} `json:"alerts"`
		}
		var raw json.RawMessage
		if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&raw); err != nil {
			httpx.WriteError(w, http.StatusBadRequest, err.Error())
			return
		}
		_ = json.Unmarshal(raw, &payload)
		for _, al := range payload.Alerts {
			slog.InfoContext(r.Context(), "alert received",
				"alertname", al.Labels["alertname"], "alert_service", al.Labels["service"],
				"severity", al.Labels["severity"], "status", al.Status)
		}
		mu.Lock()
		kept = append(kept, raw)
		if len(kept) > maxKept {
			kept = kept[len(kept)-maxKept:]
		}
		mu.Unlock()
		w.WriteHeader(http.StatusOK)
	})
	a.Mux.HandleFunc("GET /alerts", func(w http.ResponseWriter, _ *http.Request) {
		mu.Lock()
		out := append([]json.RawMessage{}, kept...)
		mu.Unlock()
		httpx.WriteJSON(w, http.StatusOK, out)
	})
	a.Mux.HandleFunc("DELETE /alerts", func(w http.ResponseWriter, _ *http.Request) {
		mu.Lock()
		kept = nil
		mu.Unlock()
		w.WriteHeader(http.StatusNoContent)
	})
	return nil
}
