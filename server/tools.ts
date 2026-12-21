import { z } from "zod";

const label = z.string().min(1).max(100).regex(/^[^\p{Cc}\p{Cf}]+$/u);
const positive = z.int().positive();
export const directory = z.strictObject({
  search: label.refine(s => s.trim() === s && !/[%_]/.test(s)).optional(),
  page: positive.max(100000).optional()
});
export const count = z.strictObject({
  professional_id: positive.optional(),
  status: z.enum(["scheduled", "completed", "cancelled", "all"]),
  date_from: z.iso.date().optional(),
  date_to: z.iso.date().optional(),
  all_dates: z.literal(true).optional()
});
const page = z.object({
  total: z.int().nonnegative(), pages: z.int().nonnegative(),
  page: positive, limit: positive, items: z.array(z.unknown())
});
const professional = z.object({ id: positive, name: label, specialty: label.nullable() });

async function read(path: "professionals" | "appointments", query: URLSearchParams) {
  const port = positive.max(65535).parse(Number(process.env.BRIDGE_PORT ?? 18761));
  const response = await fetch("http://127.0.0.1:" + port + "/" + path + "?" + query, {
    redirect: "error", signal: AbortSignal.timeout(5000),
    headers: process.env.API_KEY ? { "X-API-Key": process.env.API_KEY } : {}
  });
  if (!response.ok) {
    await response.body?.cancel();
    if ([401, 403].includes(response.status)) throw Error("access_denied");
    throw Error(response.status >= 500 ? "unavailable" : "contract_error");
  }
  if (!response.body) throw Error("invalid_evidence");
  const chunks: Uint8Array[] = [];
  let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > 262144) throw Error("invalid_evidence");
    chunks.push(chunk);
  }
  const data = page.parse(JSON.parse(Buffer.concat(chunks).toString("utf8")));
  const limit = Number(query.get("limit"));
  const current = Number(query.get("page"));
  const expected = Math.min(limit, Math.max(0, data.total - (current - 1) * limit));
  if (data.page !== current || data.limit !== limit || data.pages !== Math.ceil(data.total / limit)
      || data.items.length !== expected || current > Math.max(1, data.pages)) {
    throw Error("invalid_evidence");
  }
  return data;
}

export async function listProfessionals(input: unknown) {
  const { search, page = 1 } = directory.parse(input);
  const query = new URLSearchParams({ page: String(page), limit: "20" });
  if (search) query.set("search", search);
  const data = await read("professionals", query);
  return { ...data, items: data.items.map(item => professional.parse(item)) };
}

export async function countAppointments(input: unknown) {
  const filters = count.parse(input);
  const { date_from: start, date_to: end, all_dates, status, professional_id } = filters;
  const query = new URLSearchParams({ page: "1", limit: "1" });
  if (all_dates) {
    if (start || end) throw Error("contract_error");
  } else {
    if (!start || !end || start > end || start.startsWith("0000") || end >= "9999-12-31") {
      throw Error("contract_error");
    }
    query.set("date_from", start);
    query.set("date_to", end);
  }
  if (status !== "all") query.set("status", status);
  if (professional_id) query.set("professional_id", String(professional_id));
  const { total } = await read("appointments", query);
  return { total, filters };
}
