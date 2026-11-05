// Package roles implements each service. One binary, one role per process.
package roles

import (
	"context"
	"crypto/x509"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"strings"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/redis/go-redis/v9"

	"pager/sut/internal/config"
	"pager/sut/internal/flags"
	"pager/sut/internal/httpx"
	"pager/sut/internal/obs"
	"pager/sut/internal/release"
	"pager/sut/internal/store"
)

// App holds what every role needs.
type App struct {
	Cfg config.Config
	M   *obs.Metrics
	Mux *http.ServeMux

	closers []func()
}

func (a *App) client(peer, base string) *httpx.Client {
	return httpx.NewClient(peer, base, httpx.ClientConfig{
		Timeout: a.Cfg.ClientTimeout, Retries: a.Cfg.ClientRetries, Backoff: a.Cfg.ClientBackoff,
	}, a.M)
}

// providerClient builds the client for the third-party provider, trusting
// PROVIDER_CA_FILE when the URL is https.
func (a *App) providerClient(peer, base string) (*httpx.Client, error) {
	cc := httpx.ClientConfig{Timeout: a.Cfg.ClientTimeout, Retries: a.Cfg.ClientRetries, Backoff: a.Cfg.ClientBackoff}
	if strings.HasPrefix(base, "https://") && a.Cfg.ProviderCAFile != "" {
		pem, err := os.ReadFile(a.Cfg.ProviderCAFile)
		if err != nil {
			return nil, fmt.Errorf("read provider CA: %w", err)
		}
		pool := x509.NewCertPool()
		if !pool.AppendCertsFromPEM(pem) {
			return nil, fmt.Errorf("no certificates in %s", a.Cfg.ProviderCAFile)
		}
		cc.RootCAs = pool
	}
	return httpx.NewClient(peer, base, cc, a.M), nil
}

// flagStore starts polling feature flags from Postgres.
func (a *App) flagStore(ctx context.Context, db *pgxpool.Pool) *flags.Store {
	fs := flags.New()
	go fs.Poll(ctx, db, 3*time.Second)
	return fs
}

func (a *App) postgres(ctx context.Context) (*pgxpool.Pool, error) {
	var lastErr error
	// Postgres may still be starting; retry briefly rather than crash-looping.
	for i := 0; i < 20; i++ {
		pool, err := store.OpenPostgres(ctx, a.Cfg.DatabaseURL, a.Cfg.DBMaxConns, a.M.Wrapped)
		if err == nil {
			a.closers = append(a.closers, pool.Close)
			return pool, nil
		}
		lastErr = err
		slog.WarnContext(ctx, "postgres not ready, retrying", "error", err.Error())
		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case <-time.After(time.Second):
		}
	}
	return nil, lastErr
}

func (a *App) redis() (*redis.Client, error) {
	rdb, err := store.OpenRedis(a.Cfg.RedisAddr)
	if err != nil {
		return nil, err
	}
	a.closers = append(a.closers, func() { _ = rdb.Close() })
	return rdb, nil
}

// Run builds the role and serves until ctx is canceled.
func Run(ctx context.Context, cfg config.Config) error {
	a := &App{Cfg: cfg, M: obs.NewMetrics(cfg.Name, cfg.Version), Mux: http.NewServeMux()}
	defer func() {
		for i := len(a.closers) - 1; i >= 0; i-- {
			a.closers[i]()
		}
	}()
	a.Mux.Handle("GET /metrics", a.M.Handler())
	a.Mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte("ok"))
	})

	setup := map[string]func(context.Context, *App) error{
		"gateway":       setupGateway,
		"auth":          setupAuth,
		"orders":        setupOrders,
		"inventory":     setupInventory,
		"payments":      setupPayments,
		"notifications": setupNotifications,
		"worker":        setupWorker,
		"provider":      setupProvider,
		"alertsink":     setupAlertSink,
	}[cfg.Role]
	if setup == nil {
		return fmt.Errorf("no setup for role %q", cfg.Role)
	}
	if err := setup(ctx, a); err != nil {
		return fmt.Errorf("setup %s: %w", cfg.Role, err)
	}

	var hooks []func(*http.Request)
	if release.Has(cfg.Role, cfg.Version, release.DeprecationWarnings) {
		hooks = append(hooks, func(r *http.Request) {
			if r.URL.Path != "/metrics" && r.URL.Path != "/healthz" {
				slog.WarnContext(r.Context(), "client did not send X-Client-Version; falling back to legacy v1 serializer",
					"path", r.URL.Path)
			}
		})
	}
	srv := &http.Server{
		Addr:              fmt.Sprintf(":%d", cfg.Port),
		Handler:           httpx.Instrument(cfg.Name, a.M, a.Mux, hooks...),
		ReadHeaderTimeout: 5 * time.Second,
		// Accept errors (e.g. EMFILE) go to the structured log, not bare stderr.
		ErrorLog: slog.NewLogLogger(slog.Default().Handler(), slog.LevelError),
	}
	errc := make(chan error, 1)
	go func() { errc <- srv.ListenAndServe() }()
	slog.InfoContext(ctx, "service started", "port", cfg.Port)

	select {
	case err := <-errc:
		return err
	case <-ctx.Done():
	}
	sctx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 5*time.Second)
	defer cancel()
	if err := srv.Shutdown(sctx); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	slog.Info("service stopped")
	return nil
}

func bearer(r *http.Request) string {
	h := r.Header.Get("Authorization")
	if t, ok := strings.CutPrefix(h, "Bearer "); ok {
		return strings.TrimSpace(t)
	}
	return ""
}
