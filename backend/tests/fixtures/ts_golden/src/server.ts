import express from "express";
import { ordersRouter } from "./routes/orders";
import users from "./routes/users";
import { logger } from "@/lib/logger";

const app = express();
app.use(express.json());
app.use(logger);
app.use("/api/orders", ordersRouter);
app.use("/api/users", users);
app.get("/health", (req, res) => {
  res.json({ ok: true });
});
app.listen(3000);
