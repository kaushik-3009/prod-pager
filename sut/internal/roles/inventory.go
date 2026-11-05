package roles

import (
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"

	"github.com/jackc/pgx/v5"
	"github.com/prometheus/client_golang/prometheus"
	"github.com/redis/go-redis/v9"

	"pager/sut/internal/httpx"
)

const productsCacheKey = "cache:products"

type product struct {
	ID         int64  `json:"id"`
	SKU        string `json:"sku"`
	Name       string `json:"name"`
	PriceCents int64  `json:"price_cents"`
	Available  int64  `json:"available"`
}

type stockReq struct {
	ProductID int64 `json:"product_id"`
	Qty       int   `json:"qty"`
}

func setupInventory(ctx context.Context, a *App) error {
	db, err := a.postgres(ctx)
	if err != nil {
		return err
	}
	rdb, err := a.redis()
	if err != nil {
		return err
	}
	cacheReqs := a.M.Factory.NewCounterVec(prometheus.CounterOpts{
		Name: "cache_requests_total", Help: "Cache lookups by result (hit, miss, error).",
	}, []string{"cache", "result"})

	a.Mux.HandleFunc("GET /products", func(w http.ResponseWriter, r *http.Request) {
		cached, err := rdb.Get(r.Context(), productsCacheKey).Bytes()
		switch {
		case err == nil:
			cacheReqs.WithLabelValues("products", "hit").Inc()
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write(cached)
			return
		case errors.Is(err, redis.Nil):
			cacheReqs.WithLabelValues("products", "miss").Inc()
		default:
			// Degrade to the database rather than failing the request.
			cacheReqs.WithLabelValues("products", "error").Inc()
			slog.WarnContext(r.Context(), "cache read failed", "error", err.Error())
		}
		rows, err := db.Query(r.Context(), `
			SELECT p.id, p.sku, p.name, p.price_cents, i.available
			FROM shop.products p JOIN shop.inventory i ON i.product_id = p.id
			ORDER BY p.id LIMIT 50`)
		if err != nil {
			slog.ErrorContext(r.Context(), "products query failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "products query failed")
			return
		}
		ps, err := pgx.CollectRows(rows, pgx.RowToStructByPos[product])
		if err != nil {
			slog.ErrorContext(r.Context(), "products scan failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "products query failed")
			return
		}
		body, _ := json.Marshal(ps)
		if err := rdb.Set(r.Context(), productsCacheKey, body, a.Cfg.CacheTTL).Err(); err != nil {
			slog.WarnContext(r.Context(), "cache write failed", "error", err.Error())
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write(body)
	})

	a.Mux.HandleFunc("POST /reserve", func(w http.ResponseWriter, r *http.Request) {
		var in stockReq
		if !httpx.ReadJSON(w, r, &in) {
			return
		}
		if in.Qty < 1 {
			httpx.WriteError(w, http.StatusBadRequest, "qty must be >= 1")
			return
		}
		var price int64
		err := db.QueryRow(r.Context(), `
			UPDATE shop.inventory i
			SET available = i.available - $2, reserved = i.reserved + $2, updated_at = now()
			FROM shop.products p
			WHERE i.product_id = $1 AND p.id = i.product_id AND i.available >= $2
			RETURNING p.price_cents`, in.ProductID, in.Qty).Scan(&price)
		if errors.Is(err, pgx.ErrNoRows) {
			httpx.WriteError(w, http.StatusConflict, "out of stock or unknown product")
			return
		}
		if err != nil {
			slog.ErrorContext(r.Context(), "reserve failed", "error", err.Error(), "product_id", in.ProductID)
			httpx.WriteError(w, http.StatusInternalServerError, "reserve failed")
			return
		}
		httpx.WriteJSON(w, http.StatusOK, map[string]any{"unit_price_cents": price})
	})

	a.Mux.HandleFunc("POST /release", func(w http.ResponseWriter, r *http.Request) {
		var in stockReq
		if !httpx.ReadJSON(w, r, &in) {
			return
		}
		_, err := db.Exec(r.Context(), `
			UPDATE shop.inventory
			SET available = available + $2, reserved = GREATEST(reserved - $2, 0), updated_at = now()
			WHERE product_id = $1`, in.ProductID, in.Qty)
		if err != nil {
			slog.ErrorContext(r.Context(), "release failed", "error", err.Error(), "product_id", in.ProductID)
			httpx.WriteError(w, http.StatusInternalServerError, "release failed")
			return
		}
		w.WriteHeader(http.StatusNoContent)
	})
	return nil
}
