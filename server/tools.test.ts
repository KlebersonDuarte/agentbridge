import { afterEach, expect, test, vi } from "vitest";
import { listProfessionals, countAppointments } from "./tools.js";

afterEach(() => { vi.unstubAllGlobals(); });

function mock(data: unknown, status = 200) {
  const fn = vi.fn(async () => Response.json(data, { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

test("directory drops schedule fields", async () => {
  const person = { id: 1, name: "Ana", specialty: null };
  const get = mock({ page: 1, pages: 1, total: 1, limit: 20, items: [{ ...person, work_days: [1] }] });
  expect((await listProfessionals({ search: "Ana" })).items).toEqual([person]);
  expect(get).toHaveBeenCalledWith("http://127.0.0.1:18761/professionals?page=1&limit=20&search=Ana",
    expect.objectContaining({ redirect: "error" }));
});

test("returns total only and omits all filters", async () => {
  const get = mock({ page: 1, pages: 42, total: 42, limit: 1, items: [{ client_id: 9 }] });
  const filters = { status: "all", all_dates: true };
  expect(await countAppointments(filters)).toEqual({ total: 42, filters });
  expect(get).toHaveBeenCalledWith("http://127.0.0.1:18761/appointments?page=1&limit=1", expect.anything());
});

test.each([{search:"%"}, {page:0}, {url:"https://example.org"}, {search:"_"}])("denies %j", async input => {
  const get = mock({});
  await expect(listProfessionals(input)).rejects.toThrow();
  expect(get).not.toHaveBeenCalled();
});

test.each([{}, {client_id:1}, {all_dates:true,date_from:"2026-01-01"},
  {date_from:"2026-05-02",date_to:"2026-05-01"}, {date_from:"2026-02-30",date_to:"2026-03-01"}])(
  "rejects invalid count %j", async input => {
    const get = mock({});
    await expect(countAppointments({status:"scheduled", ...input})).rejects.toThrow();
    expect(get).not.toHaveBeenCalled();
  });

test.each([401,403,422,500])("fails on HTTP %i", async status => {
  mock({}, status);
  await expect(listProfessionals({})).rejects.toThrow();
});

test.each([{}, {page:1,limit:20,total:3,pages:1,items:[]}, "x".repeat(262145)])(
  "rejects malformed or oversized data", async data => {
    mock(data);
    await expect(listProfessionals({})).rejects.toThrow();
  });

test.each(["\u001b[31mAna", "Ana\u202e", "Ana\nLuz"])("rejects unsafe directory text", async name => {
  mock({page: 1, limit: 20, total: 1, pages: 1, items: [{id: 1, name, specialty: null}]});
  await expect(listProfessionals({})).rejects.toThrow();
});

test("keeps query delimiters inside the search parameter", async () => {
  const get = mock({page: 1, limit: 20, total: 0, pages: 0, items: []});
  await listProfessionals({search: "Ana&limit=90"});
  expect(get).toHaveBeenCalledWith("http://127.0.0.1:18761/professionals?page=1&limit=20&search=Ana%26limit%3D90",
    expect.objectContaining({redirect: "error"}));
});

test("does not follow a redirect or return its contents", async () => {
  const get = mock({detail: "private"}, 302);
  await expect(listProfessionals({})).rejects.toThrow("contract_error");
  expect(get).toHaveBeenCalledTimes(1);
});
