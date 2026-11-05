package roles

import "testing"

func TestParseOrderEvent(t *testing.T) {
	good := map[string]any{"type": "order.placed", "order_id": "42", "user_id": "7", "traceparent": "x"}
	ev, err := parseOrderEvent(good)
	if err != nil || ev.OrderID != 42 || ev.UserID != 7 {
		t.Fatalf("got %+v, %v", ev, err)
	}
	bad := []map[string]any{
		{"type": "order.cancelled", "order_id": "1", "user_id": "1"},
		{"type": "order.placed", "user_id": "1"},
		{"type": "order.placed", "order_id": "abc", "user_id": "1"},
		{},
	}
	for _, b := range bad {
		if _, err := parseOrderEvent(b); err == nil {
			t.Errorf("expected error for %v", b)
		}
	}
}

// The seed SQL computes encode(sha256(convert_to(email || ':password', 'UTF8')), 'hex').
// Vector from: printf 'user1@example.test:password' | shasum -a 256
func TestPasswordHashMatchesSeedFormula(t *testing.T) {
	const want = "cb0eaedc5c7b0fdc0218f3731664e89f434472a16e68c1ddeb7b0fae10cd7288"
	if got := PasswordHash("user1@example.test", "password"); got != want {
		t.Fatalf("PasswordHash = %s, want %s", got, want)
	}
}
