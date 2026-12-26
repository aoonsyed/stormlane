import { useEffect, useId, useRef, useState } from "react";
import { searchPlaces } from "../lib/api";
import type { Place } from "../lib/types";

interface Props {
  label: string;
  value: Place | null;
  onChange: (place: Place | null) => void;
}

/** City suggestions while typing. Street addresses are searched on Enter or with the last option. */
export function PlaceInput({ label, value, onChange }: Props) {
  const id = useId();
  const [text, setText] = useState(value?.label ?? "");
  const [options, setOptions] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [status, setStatus] = useState("");
  const pending = useRef<AbortController | null>(null);

  useEffect(() => () => pending.current?.abort(), []);

  // Swapping origin and destination changes `value` from outside.
  const [shown, setShown] = useState(value);
  if (value !== shown) {
    setShown(value);
    if (value) setText(value.label);
  }

  async function search(query: string, address: boolean) {
    pending.current?.abort();
    if (query.trim().length < 2) {
      setOptions([]);
      setStatus("");
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    if (address) setStatus("Searching addresses…");
    try {
      const places = await searchPlaces(query, address, controller.signal);
      setOptions(places);
      setActive(0);
      setStatus(address && !places.length ? "No matching address. Try adding the city and state." : "");
    } catch (error) {
      if (!controller.signal.aborted) setStatus(error instanceof Error ? error.message : "Search failed.");
    }
  }

  function choose(place: Place) {
    pending.current?.abort();
    setText(place.label);
    setOpen(false);
    setStatus("");
    onChange(place);
  }

  function onKeyDown(event: React.KeyboardEvent) {
    const last = options.length; // the row after the places is "search addresses"
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setActive((current) => (current + (event.key === "ArrowDown" ? 1 : last)) % (last + 1));
    } else if (event.key === "Enter" && open && text.trim().length >= 2) {
      event.preventDefault();
      if (active < options.length) choose(options[active]);
      else void search(text, true);
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  }

  const showList = open && text.trim().length >= 2;
  return (
    <div className="field place">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={text}
        placeholder="City or address"
        autoComplete="off"
        role="combobox"
        aria-expanded={showList}
        aria-controls={`${id}-list`}
        aria-activedescendant={showList ? `${id}-${active}` : undefined}
        aria-invalid={!value && !open && text !== ""}
        onFocus={(event) => event.target.select()}
        onChange={(event) => {
          setText(event.target.value);
          setOpen(true);
          if (value) onChange(null);
          void search(event.target.value, false);
        }}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
      />
      {showList && (
        // Keep focus in the input when an option is pressed, so blur does not close the list first.
        <ul id={`${id}-list`} role="listbox" onMouseDown={(event) => event.preventDefault()}>
          {options.map((place, i) => (
            <li
              key={`${place.lat},${place.lon}`}
              id={`${id}-${i}`}
              role="option"
              aria-selected={i === active}
              onClick={() => choose(place)}
            >
              {place.label}
            </li>
          ))}
          <li
            id={`${id}-${options.length}`}
            role="option"
            aria-selected={active === options.length}
            className="address-option"
            onClick={() => void search(text, true)}
          >
            {status || `Search street addresses for “${text.trim()}”`}
          </li>
        </ul>
      )}
    </div>
  );
}
