import { Router } from "express";
import { requireUser } from "../middleware/auth";
import { OrderService } from "@/services/orderService";
import { format, database } from "@/lib";

export const ordersRouter = Router();
const service = new OrderService();

export async function listOrders(req, res) {
  const rows = await database.order.findMany({ where: { userId: req.user.id } });
  res.json(rows.map((r) => format(r.name)));
}

ordersRouter.get("/", requireUser, listOrders);
ordersRouter.post("/", requireUser, async (req, res) => {
  const order = await service.create(req.body);
  res.status(201).json(order);
});
ordersRouter.route("/:id").get(getOrder).delete(requireUser, removeOrder);

async function getOrder(req, res) {
  res.json(await service.find(req.params.id));
}
async function removeOrder(req, res) {
  await service.cancel(req.params.id);
  res.end();
}
