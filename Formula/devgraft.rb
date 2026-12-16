class Devgraft < Formula
  desc "Senior engineering rules for every AI coding agent: 38 pillars, local RAG, post-edit guard"
  homepage "https://lingu17.github.io/Devgraft-/"
  url "https://github.com/Lingu17/Devgraft-/archive/refs/tags/v6.0.0.tar.gz"
  sha256 "da1d21b82e5375a50a27221e91c6c6150b02c6978292adf168373d21ae6da46e"
  version "6.0.0"
  license "MIT"
  head "https://github.com/Lingu17/Devgraft-.git", branch: "main"

  depends_on "python@3.12"

  def install
    libexec.install Dir["*"]
    (bin/"devgraft").write <<~SH
      #!/bin/bash
      export PYTHONPATH="#{libexec}${PYTHONPATH:+:$PYTHONPATH}"
      export DEVGRAFT_ROOT="#{libexec}"
      exec "#{Formula["python@3.12"].opt_bin}/python3.12" -m devgraft "$@"
    SH
    chmod 0755, bin/"devgraft"
  end

  def post_install
    system bin/"devgraft", "wire", "--all", "--quiet"
  end

  def caveats
    <<~EOS
      devgraft wired Claude, Gemini, Antigravity, Codex, Cursor, and OpenCode.
      Start the gateway with: devgraft
      Rerun after installing a new agent: devgraft wire --all
    EOS
  end

  test do
    assert_match "devgraft", shell_output("#{bin}/devgraft --version")
  end
end
