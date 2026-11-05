package roles

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"math/rand/v2"
	"net/http"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"time"

	"pager/sut/internal/httpx"
)

// providerKnobs are runtime-tunable behaviors of the fake third party. They
// model the outside world, so they are changed through a control port that
// is not part of the SUT's API surface (and not scraped or logged).
type providerKnobs struct {
	LatencyMS  int     `json:"latency_ms"`
	ErrorRate  float64 `json:"error_rate"`
	StatusCode int     `json:"status_code"`
}

// setupProvider is the fake third party (payment processor + email API).
// Latency is the configured base scaled by a uniform [0.5, 1.5) jitter.
func setupProvider(ctx context.Context, a *App) error {
	var seq atomic.Int64
	var knobs atomic.Pointer[providerKnobs]
	knobs.Store(&providerKnobs{LatencyMS: int(a.Cfg.ProviderLatency / time.Millisecond), StatusCode: 503})

	behave := func(w http.ResponseWriter, r *http.Request) bool {
		k := knobs.Load()
		d := time.Duration(float64(k.LatencyMS) * float64(time.Millisecond) * (0.5 + rand.Float64()))
		select {
		case <-r.Context().Done():
			return false
		case <-time.After(d):
		}
		if k.ErrorRate > 0 && rand.Float64() < k.ErrorRate {
			httpx.WriteError(w, k.StatusCode, "upstream temporarily unavailable")
			return false
		}
		return true
	}
	a.Mux.HandleFunc("POST /v1/charges", func(w http.ResponseWriter, r *http.Request) {
		if behave(w, r) {
			httpx.WriteJSON(w, http.StatusOK, map[string]any{"id": fmt.Sprintf("ch_%d", seq.Add(1)), "status": "succeeded"})
		}
	})
	a.Mux.HandleFunc("POST /v1/email", func(w http.ResponseWriter, r *http.Request) {
		if behave(w, r) {
			httpx.WriteJSON(w, http.StatusAccepted, map[string]any{"id": fmt.Sprintf("em_%d", seq.Add(1))})
		}
	})

	if a.Cfg.ControlPort > 0 {
		ctl := http.NewServeMux()
		ctl.HandleFunc("GET /", func(w http.ResponseWriter, _ *http.Request) { httpx.WriteJSON(w, 200, knobs.Load()) })
		ctl.HandleFunc("PUT /", func(w http.ResponseWriter, r *http.Request) {
			k := *knobs.Load()
			if err := json.NewDecoder(r.Body).Decode(&k); err != nil {
				httpx.WriteError(w, 400, err.Error())
				return
			}
			knobs.Store(&k)
			httpx.WriteJSON(w, 200, k)
		})
		go serveAux(ctx, &http.Server{Addr: fmt.Sprintf(":%d", a.Cfg.ControlPort), Handler: ctl, ReadHeaderTimeout: 5 * time.Second}, false)
	}
	if a.Cfg.TLSCertDir != "" {
		certs := &certReloader{dir: a.Cfg.TLSCertDir}
		if _, err := certs.get(nil); err != nil {
			return fmt.Errorf("load TLS cert: %w", err)
		}
		srv := &http.Server{
			Addr:              fmt.Sprintf(":%d", a.Cfg.TLSPort),
			Handler:           a.Mux, // same API over TLS; metrics come from the plain port
			ReadHeaderTimeout: 5 * time.Second,
			TLSConfig:         &tls.Config{GetCertificate: certs.get, MinVersion: tls.VersionTLS12},
		}
		// Like many PSP edges, close the connection after each response, so
		// every call performs a fresh TLS handshake (and sees cert changes).
		srv.SetKeepAlivesEnabled(false)
		go serveAux(ctx, srv, true)
	}
	return nil
}

func serveAux(ctx context.Context, srv *http.Server, tlsOn bool) {
	go func() {
		<-ctx.Done()
		_ = srv.Close()
	}()
	var err error
	if tlsOn {
		err = srv.ListenAndServeTLS("", "")
	} else {
		err = srv.ListenAndServe()
	}
	if err != nil && !errors.Is(err, http.ErrServerClosed) {
		slog.Error("aux server failed", "addr", srv.Addr, "error", err.Error())
	}
}

// certReloader serves tls.crt/tls.key from dir, reloading when either file's
// mtime changes, the way cert-manager-style rotations are picked up.
type certReloader struct {
	dir   string
	mu    sync.Mutex
	mtime time.Time
	cert  *tls.Certificate
}

func (c *certReloader) get(*tls.ClientHelloInfo) (*tls.Certificate, error) {
	crt, key := filepath.Join(c.dir, "tls.crt"), filepath.Join(c.dir, "tls.key")
	fi1, err := os.Stat(crt)
	if err != nil {
		return nil, err
	}
	fi2, err := os.Stat(key)
	if err != nil {
		return nil, err
	}
	m := fi1.ModTime()
	if fi2.ModTime().After(m) {
		m = fi2.ModTime()
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.cert != nil && m.Equal(c.mtime) {
		return c.cert, nil
	}
	cert, err := tls.LoadX509KeyPair(crt, key)
	if err != nil {
		if c.cert != nil {
			return c.cert, nil // keep serving the last good cert
		}
		return nil, err
	}
	c.cert, c.mtime = &cert, m
	return c.cert, nil
}
