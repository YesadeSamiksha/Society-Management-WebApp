import { BrowserRouter } from "react-router-dom";
import { ToastProvider } from "./components/common/ToastContext";
import { AppStateProvider } from "./context/AppStateContext";
import { AppRoutes } from "./routes/AppRoutes";

export function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <AppStateProvider>
          <AppRoutes />
        </AppStateProvider>
      </ToastProvider>
    </BrowserRouter>
  );
}

export default App;
