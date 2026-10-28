import { Component, useState, type ErrorInfo, type ReactNode } from "react";
import { shortAddr } from "./format";
import { metaMaskAvailable, type WalletStatus } from "./metamask";
import { navigate } from "./router";
import { Badge, ModalShell } from "./ui";

const NAV = [
  { id: "learn", label: "Thanh lý là gì?", to: "/learn", paths: ["/learn"] },
  { id: "lookup", label: "Tra cứu", to: "/", paths: ["/", "/lookup", "/case"] },
  { id: "wallet", label: "Hồ sơ ví", to: "/wallet", paths: ["/wallet"] },
  { id: "simulate", label: "Mô phỏng V4", to: "/simulate", paths: ["/simulate"] },
  { id: "stress", label: "Stress test", to: "/stress", paths: ["/stress"] },
  { id: "chat", label: "Hỏi Copilot", to: "/chat", paths: ["/chat"] },
];

export function Header({
  path,
  status,
  address,
  onConnect,
  onDisconnect,
}: {
  path: string;
  status: WalletStatus;
  address: string;
  onConnect: () => void;
  onDisconnect: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <header className="topbar">
      <button className="brand" onClick={() => navigate("/")}>
        <span className="logo">L</span>
        <span>
          Liquidation <b>Explainer</b>
        </span>
      </button>
      <nav aria-label="Điều hướng chính">
        {NAV.map((item) => (
          <button
            key={item.id}
            className={item.paths.includes(path) ? "active" : ""}
            aria-current={item.paths.includes(path) ? "page" : undefined}
            onClick={() => navigate(item.to)}
          >
            {item.label}
          </button>
        ))}
      </nav>
      <div className="header-wallet">
        <Badge tone="cyan">Ethereum</Badge>
        {status !== "connected" ? (
          <button className="connect-wallet" onClick={onConnect}>
            {status === "connecting" ? "Đang kết nối..." : status === "failed" ? "Kết nối lại" : "Kết nối ví"}
          </button>
        ) : (
          <div className="wallet-control">
            <button className="wallet-pill" onClick={() => setOpen(!open)} aria-expanded={open}>
              <i />
              {shortAddr(address)} <span>Ethereum</span>
            </button>
            {open && (
              <div className="wallet-menu">
                <span>Địa chỉ đang chọn</span>
                <strong>
                  <i />
                  {shortAddr(address)}
                </strong>
                <small>Chỉ đọc địa chỉ · không yêu cầu chữ ký</small>
                <button
                  onClick={() => {
                    onDisconnect();
                    setOpen(false);
                  }}
                >
                  Quên địa chỉ này
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer>
      <span>© 2026 Liquidation Explainer · Công cụ tham khảo, không phải lời khuyên tài chính</span>
      <span>Dữ liệu: Aave V3 Core · Aave V4 · Ethereum</span>
    </footer>
  );
}

export function WalletConnectModal({
  status,
  error,
  onClose,
  onMetaMask,
}: {
  status: WalletStatus;
  error: string;
  onClose: () => void;
  onMetaMask: () => void;
}) {
  const available = metaMaskAvailable();
  const labels: Record<WalletStatus, string> = {
    disconnected: "Chưa kết nối",
    connecting: "Đang kết nối",
    connected: "Đã kết nối",
    failed: "Kết nối thất bại",
  };
  return (
    <ModalShell onClose={onClose}>
      <div className="modal-heading">
        <h2>Chọn ví</h2>
        <p>
          Chỉ để điền sẵn địa chỉ vào ô tìm kiếm. Công cụ không yêu cầu cụm từ khôi phục, khóa riêng, chữ ký hay giao dịch.
          Mọi dữ liệu đều đọc công khai từ blockchain, nên bạn cũng có thể dán địa chỉ mà không cần kết nối.
        </p>
      </div>
      <div className={`connection-status status-${status}`}>
        <i />
        {labels[status]}
      </div>
      {error && <div className="wallet-error">{error}</div>}
      <div className="wallet-options">
        <button onClick={onMetaMask} disabled={!available || status === "connecting"}>
          <span className="wallet-mark">M</span>
          <span>
            <strong>MetaMask</strong>
            <small>{available ? "Ví trình duyệt đã phát hiện" : "Chưa phát hiện MetaMask"}</small>
          </span>
          <b>{available ? "Kết nối" : "Không khả dụng"}</b>
        </button>
      </div>
    </ModalShell>
  );
}

/** A rendering bug in one page must not blank the whole app. */
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey: string }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("page crashed", error, info.componentStack);
  }
  componentDidUpdate(prev: { resetKey: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.failed) this.setState({ failed: false });
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="page">
        <div className="card search-state lx-error">
          <div role="alert">
            <strong>Trang gặp lỗi khi hiển thị</strong>
            <p>Đây là lỗi của giao diện, không phải của dữ liệu. Thử tải lại trang hoặc quay về trang chủ.</p>
          </div>
          <button className="btn btn-secondary" onClick={() => navigate("/")}>
            Về trang chủ
          </button>
        </div>
      </main>
    );
  }
}
