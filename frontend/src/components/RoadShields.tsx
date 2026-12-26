import { roadSigns } from "../lib/shield";

/** The route's main roads as highway signs, falling back to its plain name. */
export function RoadShields({ name }: { name: string }) {
  const signs = roadSigns(name);
  if (!signs.length) return <span>{name}</span>;
  return (
    <span className="shields" role="img" aria-label={name}>
      {signs.map(({ system, number }) => (
        <svg key={system + number} viewBox="0 0 40 40" aria-hidden="true">
          {system === "I" ? (
            <>
              <path
                d="M20 1.500c4 2.500 9 3 13.500 1 3.500 6 5 12.500 4 19C36 30 29 35.500 20 38.500 11 35.500 4 30 2.500 21.500c-1-6.500.500-13 4-19 4.500 2 9.500 1.500 13.500-1Z"
                fill="#1f4c97"
                stroke="#fff"
                strokeWidth="2"
              />
              <path d="M5.500 4.200C10.500 6 15.500 5 20 2.600c4.500 2.400 9.500 3.400 14.500 1.600 1 1.800 1.800 3.800 2.300 5.800H3.200c.500-2 1.300-4 2.300-5.800Z" fill="#b3202f" />
            </>
          ) : (
            <path
              d="M8 2h24l5 6c-3 5 1 9 1 15 0 8-9 9-18 15C11 32 2 31 2 23c0-6 4-10 1-15l5-6Z"
              fill="#fff"
              stroke="#14201c"
              strokeWidth="2"
            />
          )}
          <text
            x="20"
            y={system === "I" ? 28 : 26}
            textAnchor="middle"
            fontSize={number.length > 2 ? 14 : 17}
            fill={system === "I" ? "#fff" : "#14201c"}
          >
            {number}
          </text>
        </svg>
      ))}
    </span>
  );
}
