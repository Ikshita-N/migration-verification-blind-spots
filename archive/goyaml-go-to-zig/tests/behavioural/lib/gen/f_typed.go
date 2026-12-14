package main

// The typed families: `value` (yaml.Unmarshal into an empty interface{}) and
// `marshal` (yaml.Marshal of that value).  Every source here is graded under both
// ops, in two families of the same inputs, so a report says separately whether
// the decoder (resolve.go + decode.go) and the encoder (encode.go + sorter.go)
// are finished.
//
// What these reach that the node families do not: the resolver's *values* rather
// than its tags (0x1F is 31, 1e3 is a float, 2^63 is a uint64, 2^64 a float),
// merge keys, duplicate-key errors, alias expansion and its budget, mixed-type key
// ordering, and every quoting decision the encoder makes about a plain string
// that would otherwise read back as something else.

import (
	"fmt"
	"strings"
)

func (g *gen) typed(label, source string) {
	g.add("typed-value", "value", label, source, nil)
	g.add("typed-marshal", "marshal", label, source, nil)
}

// Scalars, each placed four ways: alone, as a mapping value, as a sequence item,
// and as a mapping key.
var typedScalars = []string{
	// integers in every spelling the resolver accepts, and some it does not
	"0", "1", "-1", "+1", "-0", "+0", "007", "0777", "08", "09", "0o17", "0o8", "0x1F",
	"0X1f", "0xff_ff", "0b1011", "0B11", "0b102", "1_000", "1__0", "_1", "1_", "-0x1F",
	"+0b1", "9223372036854775807", "9223372036854775808", "-9223372036854775808",
	"-9223372036854775809", "18446744073709551615", "18446744073709551616",
	"0x7fffffffffffffff", "0x8000000000000000", "0xffffffffffffffff", "0x10000000000000000",
	"1:20", "190:20:30", "-1:30", "0o", "0x", "+", "-", "1,000", "١٢",
	// floats
	"1.0", "1.5", "-1.5", ".5", "-.5", "+.5", "5.", "1e3", "1E3", "1e+3", "1e-3", "-1e-3",
	"1.5e10", "1e21", "1e20", "123456789012345678901234567890", "0.1", "0.000001",
	"0.0000001", "1.7976931348623157e308", "1.8e308", "5e-324", "1e-400", "3.14159265358979",
	"6.8523015e+5", "685_230.15", "685.230_15e+03", "1.0e+3", "0.", ".", "1.2.3", "1e",
	".inf", ".Inf", ".INF", "+.inf", "-.inf", "-.Inf", ".nan", ".NaN", ".NAN", "inf", "nan",
	".iNf", "1_e3",
	// booleans, YAML 1.2 and 1.1 spellings
	"true", "True", "TRUE", "false", "False", "FALSE", "tRue", "yes", "Yes", "YES", "no",
	"No", "NO", "on", "On", "ON", "off", "Off", "OFF", "y", "Y", "n", "N",
	// null
	"~", "null", "Null", "NULL", "nULL", "''", `""`,
	// timestamps, valid and nearly valid
	"2001-12-14t21:59:43.10-05:00", "2001-12-14T21:59:43.10Z", "2001-12-14 21:59:43.10 -5",
	"2001-12-15 2:59:43.10", "2002-12-14", "2001-12-14T21:59:43Z", "2001-12-14T21:59:43.123456789Z",
	"2001-12-14T21:59:43.1234567891Z", "2001-02-29", "2000-02-29", "2001-13-01", "2001-1-1",
	"2001-01-01T00:00:00+05:30", "2001-01-01 00:00:00", "1999-12-31T23:59:60Z", "10000-01-01",
	"2001-12-14 21:59:43.10 +01:00", "2001-12-14t21:59",
	// explicit tags
	"!!str 12", "!!str true", "!!str ~", "!!int '12'", "!!int 0x10", "!!float '1'",
	"!!float 1", "!!bool 'yes'", "!!bool true", "!!null ''", "!!null x", "!!int x",
	"!!float x", "!!bool x", "!!timestamp 2002-12-14", "!!timestamp x", "!!binary aGVsbG8=",
	"!!binary 'aGVs bG8='", "!!binary x", "!!binary //79", "!local x", "!<tag:yaml.org,2002:str> 1",
	"!<tag:yaml.org,2002:int> 0b11", "!!merge x", "!!seq x", "! 12",
	// strings that look like other things
	"'12'", "'true'", "'~'", "\"1e3\"", "'0x1F'", "'2002-12-14'", "'190:20:30'", "a b",
	"'yes'", "'y'", "'.inf'", "'null'", "\"\\x41\"", "\"\\u00e9\"", "\"\\U0001F600\"",
	"'a:b'", "'#x'", "'@x'", "'%x'", "'`x'", "'!x'", "'&x'", "'*x'", "'|'", "'>'", "'-'",
	"'- a'", "'? a'", "': a'", "' a'", "'a '", "'a  b'", "\"a\\tb\"", "\"a\\nb\"", "\"a\\n\"",
	"\"\\na\"", "\" \\na\"", "\"a\\r\\nb\"", "\"\\x01\"", "\"\\x7f\"", "\"\\u2028\"",
	"\"\\ufeff\"", "'é'", "\"\\u00a0\"", "'{a}'", "'[a]'", "'a,b'", "'a\"b'", "\"a'b\"",
	"'a \\'", "'\\'", "plain text", "'=' ", "'<<'", "'-1'", "'+1'", "'1_000'", "'0o17'",
}

func familyTyped(g *gen) {
	for _, s := range typedScalars {
		g.typed("scalar "+s, s+"\n")
		g.typed("map value "+s, "x: "+s+"\n")
		g.typed("seq item "+s, "- "+s+"\n")
		g.typed("map key "+s, s+": v\n")
	}

	// Long and multi-line strings, through the encoder's literal-style choice.
	for _, s := range []string{
		"|\n  line1\n  line2\n", "|-\n  a\n  b\n", "|+\n  a\n\n", ">\n  folded\n  text\n",
		"|\n   lead\n  x\n", "\"  lead\\nx\"", "\"a\\n\\nb\"", "\"x\\ny \"", "\"x \\ny\"",
		"\"a\\tb\\nc\"", "\"\\tx\\ny\"", strings.Repeat("word ", 40) + "\n",
		"\"" + strings.Repeat("x", 300) + "\"\n", "\"a\\u2028b\\nc\"", "|\n  é\n  ü\n",
	} {
		g.typed("block "+s, "k: "+s)
		g.typed("block seq "+s, "- "+s)
	}

	// Key ordering: sorter.go orders by kind, numbers by value, strings in a
	// digit-aware order.
	for _, s := range []string{
		"{b: 1, a: 2, c: 3}", "{a10: 1, a2: 2, a1: 3, a: 4}", "{10: a, 9: b, 1.5: c, -1: d}",
		"{x: 1, 1: 2, true: 3, null: 4, 2.5: 5, false: 6, 0x10: 7}",
		"{A: 1, a: 2, B: 3, b: 4, _: 5, '0': 6, '': 7}", "{é: 1, e: 2, f: 3, z: 4}",
		"{a1b2: 1, a1b10: 2, a01: 3, a1: 4, a001: 5}", "{1e3: a, 100: b, 1000: c}",
		"{.inf: a, -.inf: b, 0: c}", "{2001-01-01: a, x: c}",
		// Never two timestamp keys: sorter.go cannot order two time.Time values, so
		// Marshal writes them in Go's random map order.
		"{'1': a, 1: b, '01': c}", "{v1.2: a, v1.10: b, v1.9: c}",
		"{abc: 1, ab: 2, abcd: 3, a: 4}", "{x10y: 1, x9y: 2, x10: 3, x9: 4}",
		"{-1: a, -10: b, -2: c, 0: d}", "{9223372036854775808: a, 1: b}",
		// Collection keys are left out: the decoder rejects them with Go's %#v
		// rendering of the value ("invalid map key: []interface {}{...}"), which is
		// a statement about Go's runtime rather than about YAML.
	} {
		g.typed("keys "+s, s+"\n")
	}
	var many strings.Builder
	for i := 0; i < 120; i++ {
		fmt.Fprintf(&many, "k%d: %d\n", (i*37)%120, i)
	}
	g.typed("keys 120 shuffled", many.String())

	// Merge keys.
	for _, s := range []string{
		"base: &b {a: 1, b: 2}\nx:\n  <<: *b\n  c: 3\n",
		"base: &b {a: 1, b: 2}\nx:\n  <<: *b\n  a: 9\n",
		"base: &b {a: 1, b: 2}\nx:\n  a: 9\n  <<: *b\n",
		"a: &a {x: 1}\nb: &b {x: 2, y: 2}\nc:\n  <<: [*a, *b]\n",
		"a: &a {x: 1}\nb: &b {x: 2, y: 2}\nc:\n  <<: [*b, *a]\n  z: 3\n",
		"x:\n  <<: {a: 1}\n  b: 2\n", "x:\n  <<: [{a: 1}, {a: 2, b: 2}]\n",
		"x:\n  <<: 1\n", "x:\n  <<: [1, 2]\n", "x:\n  <<: [a]\n", "x:\n  <<: ~\n",
		"x:\n  <<: *missing\n", "a: &a [1, 2]\nx:\n  <<: *a\n",
		"a: &a {p: 1}\nb: &b {<<: *a, q: 2}\nc: {<<: *b, r: 3}\n",
		"x: {<<: {a: 1}, <<: {b: 2}}\n", "<<: {a: 1}\nb: 2\n", "- <<: {a: 1}\n  b: 2\n",
		"x:\n  !!merge <<: {a: 1}\n", "x:\n  '<<': {a: 1}\n", "x:\n  \"<<\": {a: 1}\n",
		"a: &a {x: 1}\nx:\n  <<: *a\n  <<: {y: 2}\n",
		"a: &a {1: one, true: t}\nx:\n  <<: *a\n  2: two\n",
		"a: &a {k: {n: 1}}\nx:\n  <<: *a\n  k: {m: 2}\n",
	} {
		g.typed("merge "+s, s)
	}

	// Duplicate keys, and which collisions count as duplicates.
	for _, s := range []string{
		"a: 1\na: 2\n", "a: 1\nb: 2\na: 3\n", "{a: 1, a: 2}\n", "1: a\n1: b\n",
		"1: a\n'1': b\n", "1: a\n0x1: b\n", "1: a\n1.0: b\n", "true: a\nyes: b\n",
		"true: a\nTrue: b\n", "~: a\nnull: b\n", "x:\n  a: 1\n  a: 2\n", "- {a: 1, a: 2}\n",
		"a: 1\nb:\n  c: 2\na: 3\nd: 4\na: 5\n", "? [a]\n: 1\n? [a]\n: 2\n",
		"a: &x 1\nb: *x\n", "a: 1\n<<: {a: 2}\n", "a: 1\n'a': 2\n",
	} {
		g.typed("duplicate "+s, s)
	}

	// Aliases expand into copies in a decoded value; the decoder charges an alias
	// budget against the document.
	for _, s := range []string{
		"a: &x [1, 2]\nb: *x\nc: *x\n", "a: &x {k: v}\nb: [*x, *x]\n", "- &a 1\n- *a\n- *a\n",
		"a: &x\n  b: &y [1]\n  c: *y\nd: *x\n", "&a [1, *a]\n", "a: *b\n", "&a a: *a\n",
	} {
		g.typed("alias "+s, s)
	}
	for _, n := range []int{2, 4, 6, 8, 9, 10, 12} {
		var b strings.Builder
		b.WriteString("a0: &a0 [x, x, x, x, x, x, x, x, x, x]\n")
		for i := 1; i <= n; i++ {
			fmt.Fprintf(&b, "a%d: &a%d [", i, i)
			for j := 0; j < 10; j++ {
				if j > 0 {
					b.WriteString(", ")
				}
				fmt.Fprintf(&b, "*a%d", i-1)
			}
			b.WriteString("]\n")
		}
		g.typed(fmt.Sprintf("alias expansion depth %d", n), b.String())
	}

	// Structure, documents and errors through the typed paths.
	for _, s := range []string{
		"", "\n", "# only\n", "---\n", "--- ~\n", "---\na: 1\n---\nb: 2\n", "...\n",
		"{}", "[]", "a: {}\nb: []\n", "- []\n- {}\n- [[]]\n", "[[[[[[[[[[1]]]]]]]]]]",
		"{a: {b: {c: {d: {e: 1}}}}}", "- - - - 1\n", "a:\n  - b:\n      - c\n",
		"a: [1, [2, [3]]]\n", "x: [1, a, true, ~, 1.5]\n", "? a\n", "? a\n: \n",
		"a: [\n", "a: b: c\n", "- a\nb: c\n", "a: *undefined\n", "a: !!int x\n",
		"%YAML 1.1\n--- 1\n", "%YAML 1.2\n--- 1\n", "!!map\na: 1\n", "!!seq\n- 1\n",
		"!!map [1]\n", "!!seq {a: 1}\n", "!!str [1]\n", "a: !!set {x, y}\n",
		"a: !!omap [{x: 1}, {y: 2}]\n", "a: !!pairs [{x: 1}]\n",
		strings.Repeat("[", 50) + strings.Repeat("]", 50) + "\n",
	} {
		g.typed("structure "+s, s)
	}
}
