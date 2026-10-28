import { useEffect, useState } from "react";
import { ErrorBoundary, Footer, Header, WalletConnectModal } from "./Shell";
import { useMetaMask } from "./metamask";
import Case from "./pages/Case";
import Chat from "./pages/Chat";
import Home from "./pages/Home";
import Learn from "./pages/Learn";
import Lookup from "./pages/Lookup";
import Simulate from "./pages/Simulate";
import Stress from "./pages/Stress";
import WalletPage from "./pages/WalletPage";
import { navigate, useRoute } from "./router";
import { Button, Card, PageShell } from "./ui";

function NotFound() {
  return (
    <PageShell title="Không tìm thấy trang" subtitle="Đường dẫn này không tồn tại.">
      <Card className="search-state">
        <div>
          <strong>Trang bạn mở không có</strong>
          <p>Hãy quay về trang chủ.</p>
        </div>
        <Button kind="secondary" onClick={() => navigate("/")}>
          Về trang chủ
        </Button>
      </Card>
    </PageShell>
  );
}

export default function App() {
  const { path, params } = useRoute();
  const wallet = useMetaMask();
  const [modalOpen, setModalOpen] = useState(false);
  const connected = wallet.status === "connected" ? wallet.address : "";
  // The picker closes by itself once an address has been chosen.
  useEffect(() => {
    if (wallet.status === "connected") setModalOpen(false);
  }, [wallet.status]);

  let page;
  switch (path) {
    case "/":
      page = <Home connected={connected} />;
      break;
    case "/lookup":
      page = <Lookup connected={connected} />;
      break;
    case "/case":
      page = <Case />;
      break;
    case "/learn":
      page = <Learn />;
      break;
    case "/wallet":
      page = <WalletPage connected={connected} />;
      break;
    case "/simulate":
      page = <Simulate connected={connected} />;
      break;
    case "/chat":
      page = <Chat />;
      break;
    case "/stress":
      page = <Stress />;
      break;
    default:
      page = <NotFound />;
  }

  return (
    <div className="app">
      <div className="ambient" />
      <Header path={path} status={wallet.status} address={wallet.address} onConnect={() => setModalOpen(true)} onDisconnect={wallet.disconnect} />
      <ErrorBoundary resetKey={path + JSON.stringify(params)}>{page}</ErrorBoundary>
      <Footer />
      {modalOpen && (
        <WalletConnectModal
          status={wallet.status}
          error={wallet.error}
          onClose={() => wallet.status !== "connecting" && setModalOpen(false)}
          onMetaMask={async () => {
            await wallet.connect();
          }}
        />
      )}
    </div>
  );
}
