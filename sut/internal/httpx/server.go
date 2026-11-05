// Package httpx provides the instrumented HTTP server middleware and client
// used by every service.
package httpx

import (
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"strconv"
	"time"

	"go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"

	"pager/sut/internal/obs"
)

// Instrument wraps a ServeMux with RED metrics, tracing, an X-Trace-Id
// response header and error logging. The route label is the ServeMux
// pattern, never the raw path, so cardinality stays bounded.
// Optional hooks run inside the traced request, before routing.
func Instrument(service string, m *obs.Metrics, mux *http.ServeMux, hooks ...func(*http.Request)) http.Handler {
	inner := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if tid := obs.TraceID(r.Context()); tid != "" {
			w.Header().Set("X-Trace-Id", tid)
		}
		for _, h := range hooks {
			h(r)
		}
		rec := &statusRecorder{ResponseWriter: w, status: http.StatusOK}
		start := time.Now()
		mux.ServeHTTP(rec, r) // ServeMux sets r.Pattern on this request.
		elapsed := time.Since(start)

		route := r.Pattern
		if route == "" {
			route = "unmatched"
		}
		if route == "GET /metrics" || route == "GET /healthz" {
			return
		}
		m.ServerRequests.WithLabelValues(route, r.Method, strconv.Itoa(rec.status)).Inc()
		m.ServerDuration.WithLabelValues(route, r.Method).Observe(elapsed.Seconds())
		if rec.status >= 500 {
			slog.ErrorContext(r.Context(), "request failed",
				"route", route, "status", rec.status, "duration_ms", elapsed.Milliseconds())
		}
	})
	return otelhttp.NewHandler(inner, service,
		otelhttp.WithSpanNameFormatter(func(_ string, r *http.Request) string {
			return r.Method + " " + r.URL.Path
		}),
		otelhttp.WithFilter(func(r *http.Request) bool {
			return r.URL.Path != "/metrics" && r.URL.Path != "/healthz"
		}),
	)
}

type statusRecorder struct {
	http.ResponseWriter
	status int
	wrote  bool
}

func (s *statusRecorder) WriteHeader(code int) {
	if !s.wrote {
		s.status, s.wrote = code, true
	}
	s.ResponseWriter.WriteHeader(code)
}

func (s *statusRecorder) Write(b []byte) (int, error) {
	s.wrote = true
	return s.ResponseWriter.Write(b)
}

// WriteJSON writes v as JSON with the given status.
func WriteJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

// WriteError writes {"error": msg}.
func WriteError(w http.ResponseWriter, status int, msg string) {
	WriteJSON(w, status, map[string]string{"error": msg})
}

// ReadJSON decodes the body into v (max 64 KiB); on failure it writes 400 and
// returns false.
func ReadJSON(w http.ResponseWriter, r *http.Request, v any) bool {
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 64<<10))
	dec.DisallowUnknownFields()
	if err := dec.Decode(v); err != nil {
		WriteError(w, http.StatusBadRequest, "invalid json: "+err.Error())
		return false
	}
	return true
}

// WriteUpstreamError maps an error from Client.Do to a response: upstream
// 4xx pass through unchanged; 5xx, timeouts and transport errors become 502.
func WriteUpstreamError(w http.ResponseWriter, r *http.Request, peer string, err error) {
	var he *HTTPError
	if errors.As(err, &he) && he.Status >= 400 && he.Status < 500 {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(he.Status)
		_, _ = w.Write(he.Body)
		return
	}
	slog.ErrorContext(r.Context(), "upstream call failed", "peer", peer, "error", err.Error())
	WriteError(w, http.StatusBadGateway, peer+" unavailable")
}
