/** Pass to every `abort()`: without a reason it records the caller's stack, and the signal then
 * keeps what those frames reach, such as a closed lesson's DOM. Made at load, this records none. */
export const ABORTED = new DOMException('Aborted', 'AbortError');
