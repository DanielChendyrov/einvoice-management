namespace InvoiceApi.Services;

/// <summary>
/// Resolves user-facing messages to the culture of the current request.
/// Keys use dot notation (e.g. "auth.invalid_credentials").
/// If a key is missing in the current culture's resource file, the key itself
/// is returned so the caller still gets a traceable string.
/// </summary>
public interface IMessageLocalizer
{
    /// <summary>
    /// Returns the localized message for <paramref name="key"/>.
    /// </summary>
    string this[string key] { get; }

    /// <summary>
    /// Returns the localized message for <paramref name="key"/> formatted with
    /// <paramref name="args"/> using <see cref="string.Format(string, object?[])"/>
    /// semantics ({0}, {1}, ...).
    /// </summary>
    string Format(string key, params object?[] args);
}
