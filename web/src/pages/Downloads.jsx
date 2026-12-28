import { Link } from "react-router";
import { usePage } from "../hooks.js";

const Cell = ({ name, children, ...rest }) => <td data-name={name} {...rest}>{children}</td>;

/** Each installer stands for itself: without an address it is not available. */
function Row({ row }) {
  const { text } = usePage();
  if (!row.url) return <tr className="absent"><Cell name={text.file}>{row.name}</Cell><td colSpan="3">{text.missing}</td></tr>;
  return (
    <tr>
      <Cell name={text.file}><strong>{row.name}</strong><a href={row.url} rel="noopener">{row.file}</a><code className="hash">{row.sha256 || text.no_state}</code></Cell>
      <Cell name={text.size}>{row.size}</Cell>
      <Cell name={text.signature}>{row.signature}</Cell>
      <Cell name={text.tested} className={row.proven ? undefined : "untested"}>{row.tested}</Cell>
    </tr>
  );
}

function Release({ release }) {
  const { text } = usePage();
  return (
    <section className="release">
      <h2>{release.title}{release.kind && <> <span className="tag">{release.kind}</span></>}</h2>
      {release.url ? <p>{release.date} <a href={release.url} rel="noopener">{text.notes}</a></p> : <p>{text.unpublished}.</p>}
      <div className="table">
        <table className="files">
          <thead><tr><th>{`${text.file}, ${text.checksum}`}</th><th>{text.size}</th><th>{text.signature}</th><th>{text.tested}</th></tr></thead>
          <tbody>{release.rows.map((r) => <Row key={r.name} row={r} />)}</tbody>
        </table>
      </div>
    </section>
  );
}

export default function Downloads() {
  const { text, releases, repo, topic } = usePage();
  return (
    <>
      <h1>{text.downloads_title}</h1>
      <p className="lead">{text.downloads_lead}</p>
      <div className="note warning"><p>{text.warn} <Link to={topic("signatures")}>{text.check}</Link></p></div>
      {releases.map((r) => <Release key={r.title} release={r} />)}
      <p><a className="button" href={`${repo}/releases`} rel="noopener">GitHub Releases</a></p>
    </>
  );
}
