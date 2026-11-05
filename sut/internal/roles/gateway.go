package roles

import (
	"context"
	"encoding/json"
	"net/http"
	"strconv"

	"pager/sut/internal/httpx"
)

// setupGateway exposes the public API. It authenticates with auth and fans
// out to inventory and orders; it owns no data.
func setupGateway(_ context.Context, a *App) error {
	authC := a.client("auth", a.Cfg.AuthURL)
	invC := a.client("inventory", a.Cfg.InventoryURL)
	ordC := a.client("orders", a.Cfg.OrdersURL)

	verify := func(w http.ResponseWriter, r *http.Request) (int64, bool) {
		tok := bearer(r)
		if tok == "" {
			httpx.WriteError(w, http.StatusUnauthorized, "missing bearer token")
			return 0, false
		}
		var out struct {
			UserID int64 `json:"user_id"`
		}
		hdr := http.Header{"Authorization": {"Bearer " + tok}}
		if err := authC.Do(r.Context(), http.MethodGet, "/verify", hdr, nil, &out); err != nil {
			httpx.WriteUpstreamError(w, r, "auth", err)
			return 0, false
		}
		return out.UserID, true
	}

	a.Mux.HandleFunc("POST /api/login", func(w http.ResponseWriter, r *http.Request) {
		var in json.RawMessage
		if !httpx.ReadJSON(w, r, &in) {
			return
		}
		var out json.RawMessage
		if err := authC.Do(r.Context(), http.MethodPost, "/login", nil, in, &out); err != nil {
			httpx.WriteUpstreamError(w, r, "auth", err)
			return
		}
		httpx.WriteJSON(w, http.StatusOK, out)
	})

	a.Mux.HandleFunc("GET /api/products", func(w http.ResponseWriter, r *http.Request) {
		var out json.RawMessage
		if err := invC.Do(r.Context(), http.MethodGet, "/products", nil, nil, &out); err != nil {
			httpx.WriteUpstreamError(w, r, "inventory", err)
			return
		}
		httpx.WriteJSON(w, http.StatusOK, out)
	})

	a.Mux.HandleFunc("POST /api/orders", func(w http.ResponseWriter, r *http.Request) {
		uid, ok := verify(w, r)
		if !ok {
			return
		}
		var in struct {
			ProductID int64 `json:"product_id"`
			Qty       int   `json:"qty"`
		}
		if !httpx.ReadJSON(w, r, &in) {
			return
		}
		req := map[string]any{"user_id": uid, "product_id": in.ProductID, "qty": in.Qty}
		var out json.RawMessage
		if err := ordC.Do(r.Context(), http.MethodPost, "/orders", nil, req, &out); err != nil {
			httpx.WriteUpstreamError(w, r, "orders", err)
			return
		}
		httpx.WriteJSON(w, http.StatusCreated, out)
	})

	a.Mux.HandleFunc("GET /api/orders", func(w http.ResponseWriter, r *http.Request) {
		uid, ok := verify(w, r)
		if !ok {
			return
		}
		var out json.RawMessage
		path := "/orders?user_id=" + strconv.FormatInt(uid, 10)
		if err := ordC.Do(r.Context(), http.MethodGet, path, nil, nil, &out); err != nil {
			httpx.WriteUpstreamError(w, r, "orders", err)
			return
		}
		httpx.WriteJSON(w, http.StatusOK, out)
	})
	return nil
}
