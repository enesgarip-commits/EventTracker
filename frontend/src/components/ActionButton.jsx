// A button that can be inactive without losing the focus: browsers take the
// focus away from a button that becomes `disabled`, for example while saving.
export default function ActionButton({ inactive, onClick, ...props }) {
  return (
    <button
      {...props}
      aria-disabled={inactive}
      onClick={inactive ? (event) => event.preventDefault() : onClick}
    />
  );
}
