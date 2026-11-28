// Panels for steps whose backend arrives in later slices. Each shows what it can from the store.

export function DesignStep() {
  return (
    <>
      <h2>Design</h2>
      <p className="lede">Patterns, name and stickers arrive with the design layer.</p>
    </>
  );
}

export function TimelineStep() {
  return <h2>Timeline</h2>;
}
export function ArStep() {
  return <h2>AR</h2>;
}
export function OutputsStep() {
  return <h2>Outputs</h2>;
}
