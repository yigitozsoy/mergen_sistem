"""mergen-cli.exe girişi (konsol alt sistemi; PyInstaller, packaging\\mergen.spec).

    mergen-cli <komut> …       python -m mergen.cli ile aynı (çıktı borulamada da düzgün)
    mergen-cli --mcp           MCP sunucusu (stdio)

Kurulumda yanına mergen.com olarak da kopyalanır: PATHEXT'te .COM .EXE'den önce geldiği için terminalde `mergen`
yazınca bu konsol sürümü çalışır, kısayollar / Win+R ise pencereli mergen.exe'yi açar (devenv.com gibi)."""
import sys


def main():
    argv = sys.argv[1:]
    if argv[:1] == ["--mcp"]:
        from mergen.mcp import main as mcp_main
        return mcp_main()
    if argv[:1] == ["--cli"]:
        argv = argv[1:]
    from mergen.cli import main as cli_main
    return cli_main(argv)


if __name__ == "__main__":
    sys.exit(main())
