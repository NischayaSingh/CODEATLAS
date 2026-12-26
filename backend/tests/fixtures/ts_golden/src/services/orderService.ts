import { db } from "../lib/db";
import { Pricing } from "./pricing";

const MAX_LINES = 50;

interface Store {
  save(id: string): Promise<void>;
}

abstract class BaseService {
  protected audit(what: string) {
    return db.$queryRaw`INSERT INTO audit_log (what) VALUES (${what})`;
  }
}

export class OrderService extends BaseService implements Store {
  constructor(private pricing: Pricing = new Pricing()) {
    super();
  }

  async create(input: { lines: string[]; coupon?: string }) {
    if (input.lines.length > MAX_LINES) {
      throw new Error("An order can have at most 50 lines");
    }
    const total = this.pricing.total(input.lines);
    this.audit("create");
    return db.order.create({ data: { total } });
  }

  find(id: string) {
    return db.order.findUnique({ where: { id } });
  }

  cancel = async (id: string) => {
    this.audit("cancel");
    await db.order.update({ where: { id }, data: { status: "cancelled" } });
  };

  async save(id: string) {}
}
