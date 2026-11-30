import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { motion } from "motion/react";
import { HugeiconsIcon } from "@hugeicons/react";
import { Tick02Icon } from "@hugeicons/core-free-icons";

function CodeSlots({ length = 6 }) {
  const [code, setCode] = useState("");
  const [status, setStatus] = useState("idle");
  const input = useRef(null);
  const update = (value) => {
    const digits = String(value).replace(/\D/g, "").slice(0, length);
    setCode(digits);
    setStatus("idle");
    window.trailSenseOtp = digits;
    if (digits.length === length) {
      window.dispatchEvent(new CustomEvent("trailsense:otpcomplete", { detail: { code: digits } }));
    }
  };
  useEffect(() => {
    const reset = () => { setCode(""); setStatus("error"); window.trailSenseOtp = ""; input.current?.focus(); };
    const success = () => setStatus("success");
    window.addEventListener("trailsense:otp-error", reset);
    window.addEventListener("trailsense:otp-success", success);
    return () => { window.removeEventListener("trailsense:otp-error", reset); window.removeEventListener("trailsense:otp-success", success); };
  }, []);
  return <div className="code-slots" data-status={status} onClick={() => input.current?.focus()}>
    <input ref={input} className="code-slots__input" value={code} onChange={e => update(e.target.value)}
      inputMode="numeric" autoComplete="one-time-code" aria-label="Six digit verification code" maxLength={length} />
    <div className="code-slots__row" aria-hidden="true">
      {Array.from({ length }, (_, index) => <motion.span className="code-slots__slot" key={index}
        animate={code[index] ? { scale: [0.84, 1.08, 1], backgroundColor: "#f5f5f5" } : { scale: 1, backgroundColor: "#27272a" }}
        transition={{ duration: 0.25, delay: index * 0.03 }}>
        {code[index] && <motion.span initial={{ y: 8, opacity: 0 }} animate={{ y: 0, opacity: 1 }} className="code-slots__digit">{code[index]}</motion.span>}
      </motion.span>)}
    </div>
    {status === "success" && <motion.span className="code-slots__success" initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }}><HugeiconsIcon icon={Tick02Icon} size={28} /></motion.span>}
  </div>;
}

const target = document.getElementById("reactCodeSlots");
if (target) createRoot(target).render(<CodeSlots />);
