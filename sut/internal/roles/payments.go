package roles

import (
	"context"
	"errors"
	"log/slog"
	"net/http"

	"github.com/jackc/pgx/v5"

	"pager/sut/internal/flags"
	"pager/sut/internal/httpx"
)

func setupPayments(ctx context.Context, a *App) error {
	db, err := a.postgres(ctx)
	if err != nil {
		return err
	}
	psp, err := a.providerClient("provider", a.Cfg.ProviderURL)
	if err != nil {
		return err
	}
	fallback := a.client("provider-b", a.Cfg.ProviderFallbackURL)
	fl := a.flagStore(ctx, db)

	a.Mux.HandleFunc("POST /charge", func(w http.ResponseWriter, r *http.Request) {
		var in struct {
			OrderID        int64  `json:"order_id"`
			AmountCents    int64  `json:"amount_cents"`
			IdempotencyKey string `json:"idempotency_key"`
		}
		if !httpx.ReadJSON(w, r, &in) {
			return
		}
		if in.IdempotencyKey == "" || in.AmountCents <= 0 {
			httpx.WriteError(w, http.StatusBadRequest, "idempotency_key and positive amount required")
			return
		}

		// Claim the idempotency key. A replay of a succeeded charge returns the
		// original result instead of charging twice.
		var payID int64
		err := db.QueryRow(r.Context(), `
			INSERT INTO shop.payments (order_id, idempotency_key, amount_cents, status)
			VALUES ($1, $2, $3, 'pending')
			ON CONFLICT (idempotency_key) DO NOTHING
			RETURNING id`, in.OrderID, in.IdempotencyKey, in.AmountCents).Scan(&payID)
		if errors.Is(err, pgx.ErrNoRows) {
			var status, ref string
			if err := db.QueryRow(r.Context(),
				`SELECT status, coalesce(provider_ref, '') FROM shop.payments WHERE idempotency_key = $1`,
				in.IdempotencyKey).Scan(&status, &ref); err != nil {
				httpx.WriteError(w, http.StatusInternalServerError, "payment lookup failed")
				return
			}
			if status == "succeeded" {
				httpx.WriteJSON(w, http.StatusOK, map[string]any{"status": status, "provider_ref": ref, "replayed": true})
				return
			}
			httpx.WriteError(w, http.StatusConflict, "payment in state "+status)
			return
		}
		if err != nil {
			slog.ErrorContext(r.Context(), "payment insert failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "payment insert failed")
			return
		}

		var resp struct {
			ID     string `json:"id"`
			Status string `json:"status"`
		}
		client := psp
		if fl.Enabled(flags.PaymentsFallback) {
			client = fallback
		}
		perr := client.Do(r.Context(), http.MethodPost, "/v1/charges", nil,
			map[string]any{"amount_cents": in.AmountCents, "idempotency_key": in.IdempotencyKey}, &resp)
		if perr != nil {
			if _, err := db.Exec(context.WithoutCancel(r.Context()),
				`UPDATE shop.payments SET status = 'failed' WHERE id = $1`, payID); err != nil {
				slog.ErrorContext(r.Context(), "payment status update failed", "error", err.Error())
			}
			httpx.WriteUpstreamError(w, r, client.Peer, perr)
			return
		}
		if _, err := db.Exec(r.Context(),
			`UPDATE shop.payments SET status = 'succeeded', provider_ref = $2 WHERE id = $1`,
			payID, resp.ID); err != nil {
			slog.ErrorContext(r.Context(), "payment status update failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "payment update failed")
			return
		}
		httpx.WriteJSON(w, http.StatusOK, map[string]any{"status": "succeeded", "provider_ref": resp.ID})
	})
	return nil
}
