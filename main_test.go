package main

import (
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

func TestCliFileSpec(t *testing.T) {
	a, b := "/a/b/c", FileSpec{"/a/b/c", "file", "", ""}
	if res, err := parseFileSpec(a); err != nil || res != b {
		t.Fatalf("%s != %s", b, res)
	}

	a, b = "alias=1,/a/b/c", FileSpec{"/a/b/c", "file", "1", ""}
	if res, err := parseFileSpec(a); err != nil || res != b {
		t.Fatalf("%s != %s", b, res)
	}

	a, b = "alias=2,/var/log/*.log", FileSpec{"/var/log/*.log", "glob", "2", ""}
	if res, err := parseFileSpec(a); err != nil || res != b {
		t.Fatalf("%s != %s", b, res)
	}

	a, b = "alias=1,group=\"a b\",/var/log/", FileSpec{"/var/log/", "dir", "1", "a b"}
	if res, err := parseFileSpec(a); err != nil || res != b {
		t.Fatalf("%s != %s", b, res)
	}

	a = "alias=1,group=\"a b\",/var/log"
	if _, err := parseFileSpec(a); err == nil {
		t.Fatalf("expected error for directory without trailing slash")
	}
}

func getAliases(entries []*ListEntry) []string {
	aliases := make([]string, len(entries))
	for n, entry := range entries {
		aliases[n] = entry.Alias
	}
	return aliases
}

func TestListingWildcard(t *testing.T) {
	spec, _ := parseFileSpec("testdata/ex1/var/log/*.log")
	lst := createListing([]FileSpec{spec})

	if len(lst["__default__"]) != 4 {
		t.Fatalf("len(%#v) != 4\n", lst)
	}

	aliases := getAliases(lst["__default__"])
	if fmt.Sprintf("%q", aliases) != `["" "" "" ""]` {
		t.Fatal()
	}

	spec, _ = parseFileSpec("alias=logs,testdata/ex1/var/log/*.log")
	lst = createListing([]FileSpec{spec})

	aliases = getAliases(lst["__default__"])
	expect := `["logs/1.log" "logs/2.log" "logs/3.log" "logs/4.log"]`
	if fmt.Sprintf("%q", aliases) != expect {
		t.Fatalf("%q != %q", aliases, expect)
	}

}

func TestListingFile(t *testing.T) {
	spec1, _ := parseFileSpec("testdata/ex1/var/log/1.log")
	spec2, _ := parseFileSpec("testdata/ex1/var/log/2.log")
	lst := createListing([]FileSpec{spec1, spec2})

	aliases := getAliases(lst["__default__"])
	repr := fmt.Sprintf("%#q", aliases)
	if repr != "[`testdata/ex1/var/log/1.log` `testdata/ex1/var/log/2.log`]" {
		t.Fatal()
	}

	spec1, _ = parseFileSpec("group=a,alias=a.log,testdata/ex1/var/log/1.log")
	spec2, _ = parseFileSpec("group=b,alias=b.log,testdata/ex1/var/log/2.log")

	lst = createListing([]FileSpec{spec1, spec2})
	if lst["a"][0].Alias != "a.log" || !lst["a"][0].Exists {
		t.Fatal()
	}
	if lst["b"][0].Alias != "b.log" || !lst["b"][0].Exists {
		t.Fatal()
	}
}

func TestListingDir(t *testing.T) {
	spec, _ := parseFileSpec("testdata/ex1/var/log/")
	lst := createListing([]FileSpec{spec})

	if len(lst["__default__"]) != 4 {
		t.Fatalf("len(%#v) != 4\n", lst)
	}
	aliases := getAliases(lst["__default__"])
	expect := `["testdata/ex1/var/log/1.log" "testdata/ex1/var/log/2.log" "testdata/ex1/var/log/3.log" "testdata/ex1/var/log/4.log"]`
	if fmt.Sprintf("%q", aliases) != expect {
		t.Fatalf("%q != %q", aliases, expect)
	}
	for _, entry := range lst["__default__"] {
		if !fileAllowed(entry.Path) {
			t.Fatalf("%s is not allowed", entry.Path)
		}
	}

	spec, _ = parseFileSpec("alias=logs,group=dir,testdata/ex1/var/log/")
	lst = createListing([]FileSpec{spec})

	aliases = getAliases(lst["dir"])
	expect = `["logs/1.log" "logs/2.log" "logs/3.log" "logs/4.log"]`
	if fmt.Sprintf("%q", aliases) != expect {
		t.Fatalf("%q != %q", aliases, expect)
	}
}

func TestListingDirRecursive(t *testing.T) {
	dir := t.TempDir()
	if err := os.Mkdir(filepath.Join(dir, "sub"), 0o755); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"a.log", "sub/b.log"} {
		if err := os.WriteFile(filepath.Join(dir, name), []byte("line\n"), 0o644); err != nil {
			t.Fatal(err)
		}
	}

	spec, _ := parseFileSpec("alias=logs," + dir + "/")
	lst := createListing([]FileSpec{spec})

	aliases := getAliases(lst["__default__"])
	expect := fmt.Sprintf("[%q %q]", "logs/a.log", "logs/sub/b.log")
	if fmt.Sprintf("%q", aliases) != expect {
		t.Fatalf("%q != %q", aliases, expect)
	}
}

func TestConfigWithoutCommands(t *testing.T) {
	const settings = `
listen-addr = ["localhost:9000"]
relative-root = "/logs"
allow-download = false
allow-commands = ["tail"]
`
	cfg := makeConfig(settings)
	if cfg.RelativeRoot != "/logs" || cfg.AllowDownload || len(cfg.AllowCommandNames) != 1 || cfg.AllowCommandNames[0] != "tail" {
		t.Fatalf("unexpected settings: %+v", cfg)
	}
	if tail := cfg.CommandSpecs["tail"]; len(tail.Action) == 0 || tail.Action[0] != "tail" {
		t.Fatalf("expected the default tail command, got %+v", tail)
	}

	empty := makeConfig(settings + "[commands]\n")
	if len(empty.CommandSpecs) != 0 {
		t.Fatalf("explicitly empty commands should stay empty: %+v", empty.CommandSpecs)
  }
}

func TestCliFileSpecStatError(t *testing.T) {
	// A NUL byte forces Lstat to fail even when the tests run as root.
	if _, err := parseFileSpec("alias=logs,invalid\x00path"); err == nil || os.IsNotExist(err) {
		t.Fatalf("expected a file lookup error, got %v", err)
	}
}