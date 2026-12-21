import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { count, countAppointments, directory, listProfessionals } from "./tools.js";

const server = new McpServer({ name: "agentbridge", version: "0.1.0" });

async function execute(operation: () => Promise<Record<string, unknown>>) {
  try {
    const structuredContent = await operation();
    return { structuredContent, content: [{ type: "text" as const, text: JSON.stringify(structuredContent) }] };
  } catch (error) {
    const reason = error instanceof Error ? error.message : "";
    const safe = ["unavailable", "access_denied", "invalid_evidence", "contract_error"];
    const text = safe.includes(reason) ? reason : "unavailable";
    return { isError: true, content: [{ type: "text" as const, text }] };
  }
}

server.registerTool("list_professionals", {
  description: "Search the local professional directory", inputSchema: directory
}, args => execute(() => listProfessionals(args)));
server.registerTool("count_appointments", {
  description: "Count by appointment start date and status", inputSchema: count
}, args => execute(() => countAppointments(args)));

await server.connect(new StdioServerTransport());
