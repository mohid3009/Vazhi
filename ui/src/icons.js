// Phosphor icons, bundled as SVG text. Adapted from the abyss project. These are fixed
// files from the package, never record contents, so inserting them as markup is safe.
import folder from "@phosphor-icons/core/assets/regular/folder-open.svg?raw";
import files from "@phosphor-icons/core/assets/regular/files.svg?raw";
import file from "@phosphor-icons/core/assets/regular/file-text.svg?raw";
import ask from "@phosphor-icons/core/assets/regular/chat-circle-text.svg?raw";
import trail from "@phosphor-icons/core/assets/regular/path.svg?raw";
import graph from "@phosphor-icons/core/assets/regular/graph.svg?raw";
import matches from "@phosphor-icons/core/assets/regular/intersect.svg?raw";
import documents from "@phosphor-icons/core/assets/regular/envelope-simple.svg?raw";
import plus from "@phosphor-icons/core/assets/regular/plus.svg?raw";
import close from "@phosphor-icons/core/assets/regular/x.svg?raw";
import out from "@phosphor-icons/core/assets/regular/sign-out.svg?raw";
import theme from "@phosphor-icons/core/assets/regular/circle-half.svg?raw";
import users from "@phosphor-icons/core/assets/regular/users.svg?raw";
import audit from "@phosphor-icons/core/assets/regular/list-checks.svg?raw";
import settings from "@phosphor-icons/core/assets/regular/sliders-horizontal.svg?raw";
import language from "@phosphor-icons/core/assets/regular/translate.svg?raw";
import phone from "@phosphor-icons/core/assets/regular/phone.svg?raw";
import clock from "@phosphor-icons/core/assets/regular/clock.svg?raw";
import share from "@phosphor-icons/core/assets/regular/share-network.svg?raw";
import receive from "@phosphor-icons/core/assets/regular/download-simple.svg?raw";
import handset from "@phosphor-icons/core/assets/regular/device-mobile.svg?raw";
import bank from "@phosphor-icons/core/assets/regular/bank.svg?raw";
import user from "@phosphor-icons/core/assets/regular/user.svg?raw";
import cash from "@phosphor-icons/core/assets/regular/money-wavy.svg?raw";
import question from "@phosphor-icons/core/assets/regular/question.svg?raw";
import lock from "@phosphor-icons/core/assets/regular/lock-key.svg?raw";
import eye from "@phosphor-icons/core/assets/regular/eye.svg?raw";
import hide from "@phosphor-icons/core/assets/regular/eye-slash.svg?raw";
import note from "@phosphor-icons/core/assets/regular/warning-circle.svg?raw";
import mic from "@phosphor-icons/core/assets/regular/microphone.svg?raw";
import stop from "@phosphor-icons/core/assets/fill/stop-fill.svg?raw";
import logo from "./logo.svg?raw";
import model from "@phosphor-icons/core/assets/regular/cpu.svg?raw";

const ICONS = { folder, files, file, ask, trail, graph, matches, documents, plus, close, out, theme, users, audit, settings, model, language, phone, clock, share, receive, lock, eye, hide, note, handset, bank, user, cash, question, mic, stop, logo };

export function icon(name) {
  const span = document.createElement("span");
  span.className = "icon";
  span.ariaHidden = "true";
  span.innerHTML = ICONS[name] ?? "";
  return span;
}
