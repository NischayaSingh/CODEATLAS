import { useReadContract, useWriteContract } from "wagmi";
import { VAULT_ABI, VAULT_ADDRESS } from "./abi";

export function useVault() {
  const { writeContract } = useWriteContract();
  const mine = useReadContract({ address: VAULT_ADDRESS, abi: VAULT_ABI, functionName: "deposits" });
  const withdraw = () => {
    writeContract({ address: VAULT_ADDRESS, abi: VAULT_ABI, functionName: "withdraw" });
  };
  return { mine, withdraw };
}
