import { buildQuery, extractErrorMessage, ApiError, API_PREFIX } from "@/lib/api";

describe("api client helpers", () => {
  it("builds a query string and skips empty values", () => {
    expect(buildQuery({ status: "new", page: 2, search: "", severity: undefined })).toBe("?status=new&page=2");
    expect(buildQuery({})).toBe("");
  });

  it("normalises FastAPI error payloads", () => {
    expect(extractErrorMessage({ detail: "Not found" }, "x")).toBe("Not found");
    expect(extractErrorMessage({ detail: [{ msg: "field required" }, { msg: "too short" }] }, "x")).toBe("field required; too short");
    expect(extractErrorMessage(null, "fallback")).toBe("fallback");
  });

  it("exposes status and request id on ApiError", () => {
    const err = new ApiError("boom", 403, "req-1");
    expect(err.status).toBe(403);
    expect(err.requestId).toBe("req-1");
    expect(API_PREFIX).toBe("/api/v1");
  });
});
