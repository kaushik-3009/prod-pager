package roles

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"errors"
	"log/slog"
	"net/http"
	"strconv"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/redis/go-redis/v9"

	"pager/sut/internal/httpx"
)

const sessionTTL = time.Hour

// PasswordHash is the (deliberately simple, lab-only) credential hash; the
// seed SQL computes the same value: sha256(email || ':' || password).
func PasswordHash(email, password string) string {
	sum := sha256.Sum256([]byte(email + ":" + password))
	return hex.EncodeToString(sum[:])
}

func setupAuth(ctx context.Context, a *App) error {
	db, err := a.postgres(ctx)
	if err != nil {
		return err
	}
	rdb, err := a.redis()
	if err != nil {
		return err
	}

	a.Mux.HandleFunc("POST /login", func(w http.ResponseWriter, r *http.Request) {
		var in struct {
			Email    string `json:"email"`
			Password string `json:"password"`
		}
		if !httpx.ReadJSON(w, r, &in) {
			return
		}
		var id int64
		var hash string
		err := db.QueryRow(r.Context(),
			`SELECT id, password_hash FROM shop.users WHERE email = $1`, in.Email).Scan(&id, &hash)
		if errors.Is(err, pgx.ErrNoRows) {
			httpx.WriteError(w, http.StatusUnauthorized, "invalid credentials")
			return
		}
		if err != nil {
			slog.ErrorContext(r.Context(), "user lookup failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "user lookup failed")
			return
		}
		if subtle.ConstantTimeCompare([]byte(PasswordHash(in.Email, in.Password)), []byte(hash)) != 1 {
			httpx.WriteError(w, http.StatusUnauthorized, "invalid credentials")
			return
		}
		tok := newToken()
		if err := rdb.Set(r.Context(), "session:"+tok, id, sessionTTL).Err(); err != nil {
			slog.ErrorContext(r.Context(), "session store failed", "error", err.Error())
			httpx.WriteError(w, http.StatusInternalServerError, "session store failed")
			return
		}
		httpx.WriteJSON(w, http.StatusOK, map[string]any{"token": tok, "user_id": id})
	})

	a.Mux.HandleFunc("GET /verify", func(w http.ResponseWriter, r *http.Request) {
		tok := bearer(r)
		if tok == "" {
			httpx.WriteError(w, http.StatusUnauthorized, "missing token")
			return
		}
		v, err := rdb.Get(r.Context(), "session:"+tok).Result()
		if errors.Is(err, redis.Nil) {
			httpx.WriteError(w, http.StatusUnauthorized, "invalid or expired token")
			return
		}
		if err != nil {
			slog.ErrorContext(r.Context(), "session lookup failed", "error", err.Error())
			httpx.WriteError(w, http.StatusServiceUnavailable, "session store unavailable")
			return
		}
		id, err := strconv.ParseInt(v, 10, 64)
		if err != nil {
			httpx.WriteError(w, http.StatusInternalServerError, "corrupt session")
			return
		}
		httpx.WriteJSON(w, http.StatusOK, map[string]any{"user_id": id})
	})
	return nil
}

func newToken() string {
	b := make([]byte, 24)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}
