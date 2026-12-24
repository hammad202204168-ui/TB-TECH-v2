"""MCP server: lets Claude Desktop, Claude Code or any MCP client use TB TECH as a tool.

    python -m tbscreen.mcp_server              # stdio (what Claude Desktop / Claude Code start)
    python -m tbscreen.mcp_server --http 8765  # streamable HTTP on 127.0.0.1:8765

Tools    search_guidelines(query, k)   passages from the TB knowledge base, each with title, section, source link and licence
         screen_patient(...)           the app's clinical screening model for one adult (nothing is saved)
         model_facts()                 training data, number of TB cases, accuracy on an unseen country
Resource tbtech://source/{doc_id}      document metadata (title, source URL, licence)
Nothing here writes patient data, and no tool changes a stored result.

Claude Desktop (claude_desktop_config.json):
  {"mcpServers": {"tbtech": {"command": "python", "args": ["-m", "tbscreen.mcp_server"], "cwd": "<path to TB-TECH-v2>"}}}"""
import json, sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tbscreen.ai import agent, kb as kbm

INSTR = ("Reference tools for tuberculosis screening support. search_guidelines returns real passages from open-licence papers and CDC pages: quote and cite them, do not add claims they do not make. "
         "screen_patient runs a research screening model for adults (15+); it is not a diagnosis. Only a laboratory test and a doctor confirm TB.")


def build():
    try: from mcp.server.mcpserver import MCPServer as Server            # mcp 2.x
    except ImportError: from mcp.server.fastmcp import FastMCP as Server  # mcp 1.x
    srv = Server("tbtech", instructions=INSTR); kb = kbm.get()

    @srv.tool()
    def search_guidelines(query: str, k: int = 5) -> str:
        """Search the TB knowledge base (open-licence papers and CDC guidance). Returns JSON passages with source links."""
        hits = kb.search(query, max(1, min(int(k), 8)))
        return json.dumps([dict(doc_id=h["doc_id"], title=h["title"], section=h["section"], text=h["text"], source=h["source"], licence=h["licence"]) for h in hits], ensure_ascii=False)

    @srv.tool()
    def screen_patient(age: float, male: bool, cough: bool, fever: bool, nightsweats: bool, weightlost: bool, prior_tb: bool = False, cough_dur: int = 0, chestpain: bool = False, crp: float | None = None, cad: float | None = None) -> str:
        """Run the clinical TB screening model for one adult. cough_dur: 0 none,1 <1wk,2 1-2wk,3 2-4wk,4 4wk-3mo,5 3mo+. crp and cad are optional test results. Nothing is saved."""
        a = dict(age=age, male=male, cough=cough, fever=fever, nightsweats=nightsweats, weightlost=weightlost, prior_tb=prior_tb, cough_dur=cough_dur, chestpain=chestpain)
        if crp is not None: a["crp"] = crp
        if cad is not None: a["cad"] = cad
        try: return json.dumps(agent._screen(a))
        except ValueError as e: return json.dumps(dict(error=str(e)))

    @srv.tool()
    def model_facts() -> str:
        """Training data, size and accuracy of the screening model, and its known limits."""
        return json.dumps(agent._facts())

    @srv.resource("tbtech://source/{doc_id}")
    def source(doc_id: str) -> str:
        """Metadata of one knowledge-base document."""
        return json.dumps(kb.get_doc(doc_id) or dict(error="not found"))

    return srv


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]; srv = build()
    if argv[:1] == ["--http"]:
        import anyio; port = int(argv[1]) if len(argv) > 1 else 8765
        if hasattr(srv, "settings"): srv.settings.host, srv.settings.port = "127.0.0.1", port
        srv.run(transport="streamable-http"); return 0
    srv.run(); return 0


if __name__ == "__main__": sys.exit(main())
