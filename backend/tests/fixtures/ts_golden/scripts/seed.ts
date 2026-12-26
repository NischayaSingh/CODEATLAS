import { db } from "../src/lib/db";
async function main() {
  await db.order.deleteMany({});
}
main();
