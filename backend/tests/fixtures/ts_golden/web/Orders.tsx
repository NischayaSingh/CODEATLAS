import { useAuth } from "./auth";
import { useCart } from "./cart";

export function Orders() {
  const { login, logout } = useAuth();
  const add = useCart((s) => s.add);
  const cart = useCart();
  return (
    <div>
      <button onClick={() => login("ada")}>In</button>
      <button onClick={logout}>Out</button>
      <button onClick={() => add("x")}>Add</button>
      <button onClick={cart.checkout}>Buy</button>
    </div>
  );
}

function Unused() {
  return null;
}
