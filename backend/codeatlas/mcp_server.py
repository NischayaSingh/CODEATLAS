import asyncio
import json
import sys

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from .assistant.agent import PARAMS, graph_tools
from .indexing.store import load


async def serve(repo):
    load(repo)
    app = Server("codeatlas")

    @app.list_tools()
    async def tools():
        return [
            Tool(
                name=name,
                description=name.replace("_", " "),
                inputSchema={
                    "type": "object",
                    "properties": {k: {"type": "string"} for k in args},
                    "required": args,
                    "additionalProperties": False,
                },
            )
            for name, args in PARAMS.items()
        ]

    @app.call_tool()
    async def call(name, arguments):
        if name not in PARAMS:
            raise ValueError("Unknown tool")
        result = graph_tools(load(repo), set())(name, arguments)
        return [TextContent(type="text", text=json.dumps(result))]

    async with stdio_server() as (reader, writer):
        await app.run(reader, writer, app.create_initialization_options())


def main():
    asyncio.run(serve(sys.argv[1]))


if __name__ == "__main__":
    main()
