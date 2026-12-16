class CodingAgentStatusBar < Formula
  desc "Menu bar status for Claude Code, Codex and Antigravity"
  homepage "https://github.com/haoyangzhang99/CodingAgentStatusBar"
  url "https://github.com/haoyangzhang99/CodingAgentStatusBar/archive/refs/tags/v1.0.0.tar.gz"
  # Placeholder until v1.0.0 is tagged; see "Releasing" in DEVELOPMENT.md.
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"
  license "MIT"

  depends_on :macos
  depends_on "uv"

  def install
    libexec.install "src", "integrations", "assets", "pyproject.toml", "uv.lock", "install.sh", "uninstall.sh"
    # The installer needs these two as well; Homebrew keeps its own copies.
    cp ["README.md", "LICENSE"], libexec

    uv_path = { PATH: "#{formula_opt_bin("uv")}:$PATH" }
    (bin/"coding-agent-status-bar-install").write_env_script libexec/"install.sh", uv_path
    (bin/"coding-agent-status-bar-uninstall").write_env_script libexec/"uninstall.sh", uv_path
  end

  def caveats
    <<~EOS
      To set up the app, and again after each upgrade, run:
        coding-agent-status-bar-install

      It builds the app into ~/Applications, copies its files to
      ~/.local/share/coding-agent-status-bar, and adds hooks to the settings of the
      coding agents you have. It needs an internet connection.

      Before removing this package, undo all of that with:
        coding-agent-status-bar-uninstall
    EOS
  end

  test do
    assert_match "Usage: install.sh", shell_output("#{bin}/coding-agent-status-bar-install --help")
    assert_match "Usage: uninstall.sh", shell_output("#{bin}/coding-agent-status-bar-uninstall --help")

    # A hook writes down its session's status, and nothing else.
    hook = libexec/"integrations/coding-agent-status-bar-claude.py"
    event = { session_id: "test", cwd: testpath.to_s, prompt: "secret" }
    with_env(HOME: testpath.to_s, XDG_CONFIG_HOME: nil, CURSOR_VERSION: nil) do
      pipe_output("/usr/bin/python3 -I -S #{hook} prompt", event.to_json, 0)
    end
    status = (testpath/".config/coding-agent-status-bar/claude/test.json").read
    assert_equal "busy", JSON.parse(status)["status"]
    refute_match "secret", status
  end
end
