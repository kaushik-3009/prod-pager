package release

import "testing"

func TestHas(t *testing.T) {
	cases := []struct {
		role, version string
		b             Behavior
		want          bool
	}{
		{"orders", "v1.4.0", PricingOverflow, true},
		{"orders", "v1.4.0", ConnLeak, false},
		{"orders", "v1.0.0", PricingOverflow, false},
		{"inventory", "v1.4.0", PricingOverflow, false}, // version is per-service
		{"inventory", "v2.1.0", NPlusOne, true},
		{"gateway", "v1.0.1", DeprecationWarnings, true},
		{"gateway", "v1.0.0", DeprecationWarnings, false},
	}
	for _, c := range cases {
		if got := Has(c.role, c.version, c.b); got != c.want {
			t.Errorf("Has(%s,%s,%s)=%v want %v", c.role, c.version, c.b, got, c.want)
		}
	}
}

// Baseline versions must be defect-free, or every benchmark incident starts broken.
func TestBaselineVersionIsClean(t *testing.T) {
	for role, versions := range table {
		if len(versions["v1.0.0"]) != 0 {
			t.Errorf("%s v1.0.0 ships defects", role)
		}
	}
}
