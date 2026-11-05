// Package obs wires metrics, traces and logs for a service.
package obs

import (
	"net/http"

	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/collectors"
	"github.com/prometheus/client_golang/prometheus/promauto"
	"github.com/prometheus/client_golang/prometheus/promhttp"
)

// LatencyBuckets include 0.5s exactly because the gateway latency SLO is
// "99% of requests < 500ms" and the SLI is computed from the le="0.5" bucket.
var LatencyBuckets = []float64{.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10}

// Metrics holds the RED metrics shared by every service. Every series carries
// a constant `service` label so queries don't depend on scrape job naming.
type Metrics struct {
	Reg     *prometheus.Registry
	Wrapped prometheus.Registerer // adds the service label
	Factory promauto.Factory

	ServerRequests *prometheus.CounterVec   // route, method, code
	ServerDuration *prometheus.HistogramVec // route, method
	ClientRequests *prometheus.CounterVec   // peer, code
	ClientDuration *prometheus.HistogramVec // peer
	ClientRetries  *prometheus.CounterVec   // peer
}

// NewMetrics builds a registry with Go/process collectors and RED metrics.
func NewMetrics(service, version string) *Metrics {
	reg := prometheus.NewRegistry()
	wrapped := prometheus.WrapRegistererWith(prometheus.Labels{"service": service}, reg)
	wrapped.MustRegister(
		collectors.NewGoCollector(),
		collectors.NewProcessCollector(collectors.ProcessCollectorOpts{}),
	)
	f := promauto.With(wrapped)
	f.NewGauge(prometheus.GaugeOpts{
		Name:        "build_info",
		Help:        "Constant 1; carries the running version for deploy correlation.",
		ConstLabels: prometheus.Labels{"version": version},
	}).Set(1)

	return &Metrics{
		Reg:     reg,
		Wrapped: wrapped,
		Factory: f,
		ServerRequests: f.NewCounterVec(prometheus.CounterOpts{
			Name: "http_server_requests_total", Help: "Inbound HTTP requests.",
		}, []string{"route", "method", "code"}),
		ServerDuration: f.NewHistogramVec(prometheus.HistogramOpts{
			Name: "http_server_request_duration_seconds", Help: "Inbound HTTP latency.",
			Buckets: LatencyBuckets,
		}, []string{"route", "method"}),
		ClientRequests: f.NewCounterVec(prometheus.CounterOpts{
			Name: "http_client_requests_total", Help: "Outbound HTTP attempts (each retry counts).",
		}, []string{"peer", "code"}),
		ClientDuration: f.NewHistogramVec(prometheus.HistogramOpts{
			Name: "http_client_request_duration_seconds", Help: "Outbound HTTP attempt latency.",
			Buckets: LatencyBuckets,
		}, []string{"peer"}),
		ClientRetries: f.NewCounterVec(prometheus.CounterOpts{
			Name: "http_client_retries_total", Help: "Outbound HTTP retries.",
		}, []string{"peer"}),
	}
}

// Handler serves /metrics for this registry.
func (m *Metrics) Handler() http.Handler {
	return promhttp.HandlerFor(m.Reg, promhttp.HandlerOpts{})
}
