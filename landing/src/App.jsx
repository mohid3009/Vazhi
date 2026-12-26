import { useEffect, useRef, useState } from "react";
import S from "./strings.js";
import { LINKS } from "./links.js";
import badge from "./badge.svg";
import Landscape from "./Landscape.jsx";
import download from "@phosphor-icons/core/assets/regular/download-simple.svg?raw";
import github from "@phosphor-icons/core/assets/regular/github-logo.svg?raw";
import youtube from "@phosphor-icons/core/assets/regular/youtube-logo.svg?raw";
import arrow from "@phosphor-icons/core/assets/regular/arrow-right.svg?raw";
import windows from "@phosphor-icons/core/assets/regular/windows-logo.svg?raw";
import csv from "@phosphor-icons/core/assets/regular/file-csv.svg?raw";
import mobile from "@phosphor-icons/core/assets/regular/device-mobile.svg?raw";
import bank from "@phosphor-icons/core/assets/regular/bank.svg?raw";
import folder from "@phosphor-icons/core/assets/regular/folder-open.svg?raw";
import graph from "@phosphor-icons/core/assets/regular/graph.svg?raw";
import lock from "@phosphor-icons/core/assets/regular/lock-simple.svg?raw";
import translate from "@phosphor-icons/core/assets/regular/translate.svg?raw";

const Icon = ({ svg }) => <span className="icon" aria-hidden="true" dangerouslySetInnerHTML={{ __html: svg }} />;

// "*word*" in a headline becomes the accent word.
const accent = (text) => text.split("*").map((part, i) => (i % 2 ? <em key={i}>{part}</em> : part));

function LinkButton({ href, icon, label, soon, primary }) {
  const body = <><Icon svg={icon} />{label}{!href && <small>{soon}</small>}</>;
  const className = primary ? "btn primary" : "btn";
  return href
    ? <a className={className} href={href} rel="noreferrer">{body}</a>
    : <button className={className} type="button" disabled>{body}</button>;
}

function Buttons({ t }) {
  return (
    <div className="buttons">
      <LinkButton primary href={LINKS.installer} icon={download} label={t("installer")} soon={t("soon")} />
      <LinkButton href={LINKS.github} icon={github} label={t("github")} soon={t("soon")} />
      <LinkButton href={LINKS.youtube} icon={youtube} label={t("youtube")} soon={t("soon")} />
    </div>
  );
}

// Counts up the first time it is seen. The built page already holds the final figure.
function Count({ to }) {
  const ref = useRef(null);
  const [shown, setShown] = useState(to);
  useEffect(() => {
    const end = parseInt(to, 10);
    if (!end || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame;
    const seen = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      seen.disconnect();
      const start = performance.now();
      const step = (now) => {
        const p = Math.min((now - start) / 1400, 1);
        setShown(Math.round(end * (1 - (1 - p) ** 3)) + to.slice(String(end).length));
        if (p < 1) frame = requestAnimationFrame(step);
      };
      frame = requestAnimationFrame(step);
    }, { threshold: 0.6 });
    seen.observe(ref.current);
    return () => { seen.disconnect(); cancelAnimationFrame(frame); };
  }, [to]);
  return <dd ref={ref}>{shown}</dd>;
}

// The system facts are fixed: the app is built for Windows on x64 only, so they are not menus.
function GetBox({ t }) {
  const repo = <><Icon svg={github} /><span>{t("repo")}</span>{!LINKS.github && <small>{t("soon")}</small>}</>;
  return (
    <div className="getbox night">
      {LINKS.github ? <a className="field" href={LINKS.github} rel="noreferrer">{repo}</a> : <p className="field">{repo}</p>}
      <p className="hint">{t("repoHint")}</p>
      <div className="getrow">
        <p className="field fact"><small>{t("os")}</small>Windows</p>
        <p className="field fact"><small>{t("arch")}</small>x64</p>
        <LinkButton primary href={LINKS.installer} icon={download} label={t("installer")} soon={t("soon")} />
      </div>
      <p className="hint">{t("cpuHint")}</p>
    </div>
  );
}

const Head = ({ t, eyebrow, title, text }) => (
  <div className="head">
    <p className="eyebrow">{t(eyebrow)}</p>
    <h2>{accent(t(title))}</h2>
    {text && <p className="lead">{t(text)}</p>}
  </div>
);

const Sources = ({ t, list }) => (
  <ul className="chips">
    {list.map(([f, n]) => <li key={f + n}>{t("row").replace("{f}", f).replace("{n}", n)}</li>)}
  </ul>
);

// Figures from the demo case. Dashed only where the app would dash: a possible match.
const NODES = [
  { id: "v", x: 70, y: 180, label: "…0001" },
  { id: "a", x: 260, y: 180, label: "…4471" },
  { id: "b", x: 460, y: 80, label: "…9023" },
  { id: "c", x: 460, y: 280, label: "…1188" },
  { id: "d", x: 690, y: 80, label: "…7750", ghost: true },
  { id: "e", x: 690, y: 280, label: "…0061", ghost: true },
];
const EDGES = [
  { from: "v", to: "a", amount: "₹4,80,000", match: "inRecords", d: "M70 180 H260", at: [165, 168] },
  { from: "a", to: "b", amount: "₹2,50,000", match: "inRecords", d: "M260 180 C360 180 360 80 460 80", at: [330, 105] },
  { from: "a", to: "c", amount: "₹2,00,000", match: "inRecords", d: "M260 180 C360 180 360 280 460 280", at: [330, 268] },
  { from: "b", to: "d", amount: "₹2,45,000", match: "noStatement", d: "M460 80 H690", at: [575, 68] },
  { from: "c", to: "e", amount: "₹50,000", match: "check", d: "M460 280 H690", at: [575, 268], dashed: true },
];
const name = (id) => NODES.find((n) => n.id === id).label;

function Trail({ t }) {
  const ref = useRef(null);
  const [run, setRun] = useState(0); // 0: shown finished. Each new number replays.
  useEffect(() => {
    const seen = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setRun(1); seen.disconnect(); } }, { threshold: 0.4 });
    seen.observe(ref.current);
    return () => seen.disconnect();
  }, []);
  return (
    <figure ref={ref} className="trail">
      <div className="pan">
        <svg key={run} className={run ? "play" : ""} viewBox="0 0 760 340" aria-hidden="true">
          {EDGES.map((e, i) => (
            <g key={e.d} style={{ "--i": i }}>
              <path className={e.dashed ? "edge dashed" : "edge"} d={e.d} pathLength={e.dashed ? undefined : 1} />
              <circle className="dot" r="6" style={{ offsetPath: `path("${e.d}")` }} />
              <text className="amount" x={e.at[0]} y={e.at[1]}>{e.amount}</text>
            </g>
          ))}
          {EDGES.filter((e) => !e.dashed).map((e, i) => <circle key={e.d} className="flow" r="3" style={{ offsetPath: `path("${e.d}")`, "--i": i }} />)}
          {NODES.map((n) => (
            <g key={n.id} transform={`translate(${n.x} ${n.y})`}>
              <rect className={n.ghost ? "node ghost" : "node"} x="-11" y="-11" width="22" height="22" transform="rotate(45)" />
              <text y="36">{n.id === "v" ? t("victim") : n.label}</text>
            </g>
          ))}
        </svg>
      </div>
      <ol className="sr-only">
        {EDGES.map((e) => <li key={e.d}>{name(e.from)} → {name(e.to)}: {e.amount}, {t(e.match)}</li>)}
      </ol>
      <figcaption>
        <span>{t("made")}. …7750: {t("noStatement")}. …0061: {t("check")}.</span>
        <button className="btn" type="button" onClick={() => setRun((r) => r + 1)}>{t("again")}</button>
      </figcaption>
    </figure>
  );
}

function Links({ t }) {
  return (
    <svg className="links" viewBox="0 0 560 200" role="img" aria-label={t("c3Text")}>
      <path d="M280 100 C190 100 190 40 110 40" />
      <path d="M280 100 C370 100 370 40 450 40" />
      <path d="M280 100 C190 100 190 160 110 160" />
      <path d="M110 160 C220 195 340 195 450 160" />
      {["M280 100 C190 100 190 40 110 40", "M280 100 C370 100 370 40 450 40", "M280 100 C190 100 190 160 110 160"].map((d, i) => (
        <circle key={d} className="flow" r="3.5" style={{ offsetPath: `path("${d}")`, "--i": i }} />
      ))}
      <rect className="hub" x="232" y="52" width="96" height="96" rx="18" />
      <circle className="phone" cx="280" cy="100" r="18" />
      <circle className="phone" cx="110" cy="160" r="14" />
      <rect className="imei" x="97" y="27" width="26" height="26" />
      <rect className="account" x="438" y="28" width="24" height="24" transform="rotate(45 450 40)" />
      <path className="case" d="M442 146h16l8 14-8 14h-16l-8-14z" />
    </svg>
  );
}

const TILES = [windows, csv, bank, folder, graph, lock, translate];
const STATS = [["0", "zero", "zeroSub"], ["2.3s", "fast", "fastSub"], ["3GB", "size", "sizeSub"], ["0", "sent", "sentSub"]];
const READS = ["r1", "r2", "r3", "r4", "CSV", "Excel", "PDF", "Word"];
const CARDS = ["c1", "c2", "c3"];
const STEPS = ["s1", "s2", "s3", "s4"];
const FEATURES = [["fRust", mobile], ["fModel", graph], ["fDb", folder], ["fShare", lock], ["fAudit", bank], ["fDocs", translate]];
const FAQ = ["k1", "k2", "k3", "k4", "k5", "k6"];
const NAV = [["trail", "navTrail"], ["how", "navHow"], ["faq", "navFaq"]];

export default function App({ lang }) {
  const ta = lang === "ta";
  const t = (key) => S[key]?.[ta ? 1 : 0] ?? key;
  const preview = {
    c1: (
      <div className="mock">
        <p className="bubble">{t("q3")}</p>
        <p>{t("a3")}</p>
        <Sources t={t} list={[["4471.csv", 12]]} />
      </div>
    ),
    c2: (
      <div className="mock">
        {[["…4471", "₹45,000"], ["…1188", "₹31,000"], ["…9023", "₹7,000"], ["…7750", t("mNoStatement")]].map(([n, v]) => (
          <p key={n} className="line"><span><i className="shape account" />{n}</span><b>{v}</b></p>
        ))}
      </div>
    ),
    c3: <div className="mock"><Links t={t} /></div>,
  };
  return (
    <>
      <div className="progress" aria-hidden="true" />
      <header>
        <a className="brand" href="#top"><img src={badge} alt="" width="32" height="32" /><span>{ta ? "வழி" : <>Vaz<em>hi</em></>}</span></a>
        <nav>
          {NAV.map(([id, k]) => <a key={id} className="navlink" href={"#" + id}>{t(k)}</a>)}
          <div className="lang" role="group" aria-label={t("language")}>
            {[["en", "English", ta ? "../" : "./"], ["ta", "தமிழ்", ta ? "./" : "ta/"]].map(([code, label, href]) => (
              <a key={code} href={href} lang={code} aria-current={code === lang ? "page" : undefined}>{label}</a>
            ))}
          </div>
          <a className="btn primary" href="#get">{t("get")}<Icon svg={arrow} /></a>
        </nav>
      </header>

      <main id="top">
        <section className="hero dots">
          <ul className="float" aria-hidden="true">
            {TILES.map((svg, i) => <li key={i}><Icon svg={svg} /></li>)}
          </ul>
          <p className="pill"><b>Offline</b>{t("badge")}</p>
          <h1>{accent(t("heroTitle"))}</h1>
          <p className="lead">{t("heroText")}</p>
          <GetBox t={t} />
          <div className="buttons">
            <LinkButton href={LINKS.youtube} icon={youtube} label={t("youtube")} soon={t("soon")} />
          </div>
        </section>

        <section className="stats night">
          <dl>
            {STATS.map(([n, k, sub]) => <div key={k}><Count to={n} /><dt>{t(k)}<small>{t(sub)}</small></dt></div>)}
          </dl>
          <p className="small">{t("factsNote")}</p>
        </section>

        <div className="rail">
          <p className="mono">{t("reads")}</p>
          <div className="marquee">
            {[0, 1].map((copy) => (
              <ul key={copy} aria-hidden={copy ? "true" : undefined}>
                {READS.map((k) => <li key={k}>{t(k)}</li>)}
              </ul>
            ))}
          </div>
        </div>

        <section>
          <Head t={t} eyebrow="eyebrowDo" title="doTitle" />
          <ol className="cards">
            {CARDS.map((k, i) => (
              <li key={k}>
                <div className="stage dots">{preview[k]}</div>
                <div className="body"><span className="mono">0{i + 1}</span><h3>{t(k)}</h3><p>{t(k + "Text")}</p></div>
              </li>
            ))}
          </ol>
        </section>

        <section id="trail" className="wrapnight">
          <div className="panel night">
            <Head t={t} eyebrow="eyebrowTrail" title="trailTitle" text="trailText" />
            <Trail t={t} />
          </div>
        </section>

        <section id="how">
          <Head t={t} eyebrow="eyebrowHow" title="howTitle" />
          <ol className="steps">
            {STEPS.map((k) => <li key={k}><h3>{t(k)}</h3><p>{t(k + "Text")}</p></li>)}
          </ol>
        </section>

        <section>
          <Head t={t} eyebrow="eyebrowFeat" title="featTitle" />
          <ul className="features">
            {FEATURES.map(([k, svg]) => <li key={k} className="card"><Icon svg={svg} /><h3>{t(k)}</h3><p>{t(k + "Text")}</p></li>)}
          </ul>
        </section>

        <section id="faq">
          <Head t={t} eyebrow="eyebrowFaq" title="faqTitle" />
          <div className="faq">
            {FAQ.map((k) => <details key={k}><summary>{t(k)}</summary><p>{t(k + "a")}</p></details>)}
          </div>
        </section>

        <section id="get" className="end dots">
          <img src={badge} alt="" width="64" height="64" />
          <h2>{accent(t("endTitle"))}</h2>
          <Buttons t={t} />
        </section>
      </main>

      <footer>
        <div className="cols">
          <div>
            <p className="brand"><img src={badge} alt="" width="32" height="32" />{ta ? "வழி" : "Vazhi"}</p>
            <p className="small">{t("footText")}</p>
          </div>
          <div>
            <p className="mono">{t("onPage")}</p>
            {NAV.map(([id, k]) => <a key={id} href={"#" + id}>{t(k)}</a>)}
          </div>
          <div>
            <p className="mono">{t("project")}</p>
            {[["installer", LINKS.installer], ["github", LINKS.github], ["youtube", LINKS.youtube]].map(([k, href]) =>
              href ? <a key={k} href={href} rel="noreferrer">{t(k)}</a> : <span key={k}>{t(k)} · {t("soon")}</span>)}
          </div>
        </div>
        <div className="scene">
          <p className="wordmark" aria-hidden="true">{ta ? "வழி" : "vazhi"}</p>
          <Landscape />
        </div>
      </footer>
    </>
  );
}
