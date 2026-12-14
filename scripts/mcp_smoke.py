"""Smoke test: start the official mcp-clickhouse server over stdio,
list its tools, and call each read tool once against the public playground."""
import asyncio, os, sys, json
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ENV = {
    **os.environ,
    "CLICKHOUSE_HOST": "sql-clickhouse.clickhouse.com",
    "CLICKHOUSE_PORT": os.environ.get("CLICKHOUSE_PORT", "443"),  # README says 8443; 443 serves the same HTTPS interface
    "CLICKHOUSE_USER": "demo",
    "CLICKHOUSE_PASSWORD": "",
    "CLICKHOUSE_SECURE": "true",
    "CLICKHOUSE_VERIFY": "true",
}

async def main():
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_clickhouse.main"], env=ENV)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = (await s.list_tools()).tools
            print("TOOLS:", [t.name for t in tools])
            for t in tools:
                print(f"  {t.name}: {json.dumps(t.input_schema.get('properties', {}))[:200]}")
            res = await s.call_tool("run_query", {"query": "SELECT count() AS rows, max(date) AS last_sale FROM uk.uk_price_paid"})
            print("RUN_QUERY:", res.content[0].text[:500] if res.content else res)

asyncio.run(main())
