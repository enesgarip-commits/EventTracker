// Screen readers often miss a message that appears together with its live
// region, so the region is always there and only the message comes and goes.
export default function StatusMessage({
  className = 'form-success',
  children,
}) {
  return (
    <div role="status">
      {children && <p className={className}>{children}</p>}
    </div>
  );
}
