import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Overview } from "./pages/Overview";
import { Backtest } from "./pages/Backtest";
import { Runs } from "./pages/Runs";
import { Strategies } from "./pages/Strategies";
import { Datasets } from "./pages/Datasets";
import { Journal } from "./pages/Journal";
import { Settings } from "./pages/Settings";
import { Mt5Demo } from "./pages/Mt5Demo";
import { Intelligence } from "./pages/Intelligence";
import { Results } from "./pages/Results";
import { Studio } from "./pages/Studio";
import { Discovery } from "./pages/Discovery";
import { Forward } from "./pages/Forward";
import { SessionLab } from "./pages/SessionLab";
import { Data } from "./pages/Data";
import { NotFound } from "./pages/NotFound";
import "./styles.css";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Overview />} />
          <Route path="/backtest" element={<Backtest />} />
          <Route path="/intelligence" element={<Intelligence />} />
          <Route path="/results/:id" element={<Results />} />
          <Route path="/studio" element={<Studio />} />
          <Route path="/discovery" element={<Discovery />} />
          <Route path="/forward" element={<Forward />} />
          <Route path="/session-lab" element={<SessionLab />} />
          <Route path="/data" element={<Data />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/strategies" element={<Strategies />} />
          <Route path="/datasets" element={<Datasets />} />
          <Route path="/journal" element={<Journal />} />
          <Route path="/mt5-demo" element={<Mt5Demo />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
