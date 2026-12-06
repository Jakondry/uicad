// TEST signing key. Used only when PAYMENT_MODE is "test". Licences signed with it work only in a test build of UI-CAD Pro.
// It is public on purpose. The live key is the Worker secret LICENCE_PRIVATE_JWK and is never stored in this repository.
export const TEST_PRIVATE_JWK = {"key_ops":["sign"],"ext":true,"kty":"EC","x":"RVjXAxU858QTr64j1a19HzJUyM8q3mUtt-qmqBMjnHM","y":"d9hJV3jQZYRgKkZor0Mvxao-uVKGogQbN9T9uxXdEZc","crv":"P-256","d":"Tn6yD3Kqp1CRI_dLyvMlL4yTNBm5jJCBIatCT30Nkzw"};
