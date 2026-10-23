// Optional convenience: read the address currently selected in MetaMask, to pre-fill search boxes.
// Only `eth_requestAccounts` is ever called: no signature, no transaction, no key access.
import { useCallback, useEffect, useState } from "react";

export type WalletStatus = "disconnected" | "connecting" | "connected" | "failed";

interface EthereumProvider {
  request: (args: { method: string; params?: unknown[] }) => Promise<unknown>;
  isMetaMask?: boolean;
  on?: (event: string, handler: (...args: unknown[]) => void) => void;
  removeListener?: (event: string, handler: (...args: unknown[]) => void) => void;
}
const provider = () => (window as Window & { ethereum?: EthereumProvider }).ethereum;

export const metaMaskAvailable = () => Boolean(provider()?.isMetaMask);

const ADDRESS = /^0x[0-9a-fA-F]{40}$/;

export function useMetaMask() {
  const [status, setStatus] = useState<WalletStatus>("disconnected");
  const [address, setAddress] = useState("");
  const [error, setError] = useState("");

  const connect = useCallback(async () => {
    const p = provider();
    if (!p?.isMetaMask) {
      setStatus("failed");
      setError("Không tìm thấy MetaMask trong trình duyệt này.");
      return;
    }
    setStatus("connecting");
    setError("");
    try {
      const accounts = await p.request({ method: "eth_requestAccounts" });
      const first = Array.isArray(accounts) ? accounts[0] : undefined;
      if (typeof first !== "string" || !ADDRESS.test(first)) throw new Error("Không nhận được địa chỉ ví hợp lệ.");
      setAddress(first);
      setStatus("connected");
    } catch (e) {
      setStatus("failed");
      const code = (e as { code?: number }).code;
      setError(code === 4001 ? "Bạn đã từ chối yêu cầu kết nối." : e instanceof Error ? e.message : "Kết nối không thành công.");
    }
  }, []);

  /** MetaMask has no real "disconnect" call; this only makes the page forget the address. */
  const disconnect = useCallback(() => {
    setAddress("");
    setStatus("disconnected");
    setError("");
  }, []);

  useEffect(() => {
    const p = provider();
    if (!p?.on || status !== "connected") return;
    const onChange = (accounts: unknown) => {
      const first = Array.isArray(accounts) ? accounts[0] : undefined;
      if (typeof first === "string" && ADDRESS.test(first)) setAddress(first);
      else disconnect();
    };
    p.on("accountsChanged", onChange);
    return () => p.removeListener?.("accountsChanged", onChange);
  }, [status, disconnect]);

  return { status, address, error, connect, disconnect };
}
