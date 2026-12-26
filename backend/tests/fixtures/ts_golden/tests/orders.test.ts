import request from "supertest";
import { OrderService } from "../src/services/orderService";
import { Pricing } from "@/services/pricing";

describe("orders", () => {
  let service: OrderService;
  beforeEach(() => {
    service = new OrderService();
  });
  it("creates an order", async () => {
    const made = await service.create({ lines: [] });
    expect(made).toBeTruthy();
  });
  it("refuses long orders", async () => {
    await expect(service.create({ lines: Array(51) })).rejects.toThrow("at most 50");
  });
  it("asks for sign-in", async () => {
    await request(app).get("/api/orders").expect(401);
  });
  test.each([1, 2])("prices %i lines", (n) => {
    new Pricing().total(Array(n));
  });
});
