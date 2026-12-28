/** Something went wrong while drawing. The texts may be missing here, so it is short and in both languages. */
export default function Failed() {
  return (
    <main className="page narrow">
      <h1>This page could not be shown</h1>
      <p lang="km">មិនអាចបង្ហាញទំព័រនេះបានទេ</p>
      <p><a className="button main" href={import.meta.env.BASE_URL}>TUFU DB Tools</a></p>
    </main>
  );
}
