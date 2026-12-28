export default function Points({ items }) {
  return <ul className="care">{items.map((x) => <li key={x}>{x}</li>)}</ul>;
}
