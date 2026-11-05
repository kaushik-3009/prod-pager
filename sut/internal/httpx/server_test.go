package httpx

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/prometheus/client_golang/prometheus/testutil"

	"pager/sut/internal/obs"
)

func TestInstrumentUsesRoutePatternNotPath(t *testing.T) {
	m := obs.NewMetrics("svc", "t")
	mux := http.NewServeMux()
	mux.HandleFunc("GET /items/{id}", func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusTeapot)
	})
	mux.HandleFunc("GET /boom", func(w http.ResponseWriter, _ *http.Request) {
		WriteError(w, http.StatusInternalServerError, "x")
	})
	h := Instrument("svc", m, mux)

	for _, p := range []string{"/items/1", "/items/2", "/boom", "/nope"} {
		h.ServeHTTP(httptest.NewRecorder(), httptest.NewRequestWithContext(context.Background(), http.MethodGet, p, nil))
	}
	if got := testutil.ToFloat64(m.ServerRequests.WithLabelValues("GET /items/{id}", "GET", "418")); got != 2 {
		t.Errorf("pattern-labelled count = %v, want 2", got)
	}
	if got := testutil.ToFloat64(m.ServerRequests.WithLabelValues("GET /boom", "GET", "500")); got != 1 {
		t.Errorf("500 count = %v, want 1", got)
	}
	if got := testutil.ToFloat64(m.ServerRequests.WithLabelValues("unmatched", "GET", "404")); got != 1 {
		t.Errorf("unmatched count = %v, want 1", got)
	}
	if n := testutil.CollectAndCount(m.ServerRequests); n != 3 {
		t.Errorf("series = %d, want 3 (no per-path cardinality)", n)
	}
}

func TestWriteUpstreamErrorPassesThrough4xxAndMaps5xxTo502(t *testing.T) {
	r := httptest.NewRequestWithContext(context.Background(), http.MethodGet, "/", nil)
	w := httptest.NewRecorder()
	WriteUpstreamError(w, r, "inv", &HTTPError{Peer: "inv", Status: 409, Body: []byte(`{"error":"oos"}`)})
	if w.Code != 409 || w.Body.String() != `{"error":"oos"}` {
		t.Errorf("4xx passthrough: got %d %q", w.Code, w.Body.String())
	}
	w = httptest.NewRecorder()
	WriteUpstreamError(w, r, "inv", &HTTPError{Peer: "inv", Status: 503})
	if w.Code != 502 {
		t.Errorf("5xx mapping: got %d, want 502", w.Code)
	}
}
