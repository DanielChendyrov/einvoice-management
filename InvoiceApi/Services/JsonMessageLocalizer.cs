using System.Collections.Concurrent;
using System.Globalization;
using System.Text.Json;

namespace InvoiceApi.Services;

/// <summary>
/// A simple JSON-backed localizer. Each supported culture has its own
/// <c>Resources/messages.{culture}.json</c> file with a nested object of
/// translations; we flatten that to dot-notation keys and cache the result
/// per culture.
///
/// The active culture comes from <see cref="CultureInfo.CurrentUICulture"/>,
/// which <c>RequestLocalizationMiddleware</c> sets per request based on the
/// <c>Accept-Language</c> header (or the default culture).
/// </summary>
public class JsonMessageLocalizer : IMessageLocalizer
{
    private readonly string _resourcesRoot;
    private readonly string _defaultCulture;
    private readonly ConcurrentDictionary<string, IReadOnlyDictionary<string, string>> _cache = new();
    private readonly ILogger<JsonMessageLocalizer> _logger;

    public JsonMessageLocalizer(
        IWebHostEnvironment env,
        IConfiguration config,
        ILogger<JsonMessageLocalizer> logger)
    {
        _resourcesRoot = Path.Combine(env.ContentRootPath, "Resources");
        _defaultCulture = config["Localization:DefaultCulture"] ?? "vi";
        _logger = logger;
    }

    public string this[string key] => Resolve(key) ?? key;

    public string Format(string key, params object?[] args)
    {
        var template = Resolve(key) ?? key;
        if (args.Length == 0) return template;

        try
        {
            return string.Format(CultureInfo.CurrentCulture, template, args);
        }
        catch (FormatException ex)
        {
            _logger.LogWarning(ex,
                "Format error for localization key '{Key}' with template '{Template}'",
                key, template);
            return template;
        }
    }

    private string? Resolve(string key)
    {
        var culture = CultureInfo.CurrentUICulture.Name;

        // Try exact match first (e.g. "vi-VN"), then the neutral form ("vi"),
        // then fall back to the configured default culture.
        if (TryGet(culture, key, out var value)) return value;

        var neutral = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;
        if (!string.Equals(neutral, culture, StringComparison.OrdinalIgnoreCase)
            && TryGet(neutral, key, out value))
        {
            return value;
        }

        if (!string.Equals(_defaultCulture, culture, StringComparison.OrdinalIgnoreCase)
            && !string.Equals(_defaultCulture, neutral, StringComparison.OrdinalIgnoreCase)
            && TryGet(_defaultCulture, key, out value))
        {
            return value;
        }

        return null;
    }

    private bool TryGet(string culture, string key, out string value)
    {
        var dict = _cache.GetOrAdd(culture, Load);
        return dict.TryGetValue(key, out value!);
    }

    private IReadOnlyDictionary<string, string> Load(string culture)
    {
        var path = Path.Combine(_resourcesRoot, $"messages.{culture}.json");
        if (!File.Exists(path))
        {
            _logger.LogWarning("Locale file missing: {Path}", path);
            return new Dictionary<string, string>();
        }

        try
        {
            using var stream = File.OpenRead(path);
            using var doc = JsonDocument.Parse(stream);
            var flat = new Dictionary<string, string>(StringComparer.Ordinal);
            Flatten(doc.RootElement, prefix: null, flat);
            return flat;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to load locale file: {Path}", path);
            return new Dictionary<string, string>();
        }
    }

    private static void Flatten(JsonElement element, string? prefix, IDictionary<string, string> output)
    {
        switch (element.ValueKind)
        {
            case JsonValueKind.Object:
                foreach (var prop in element.EnumerateObject())
                {
                    var nextKey = string.IsNullOrEmpty(prefix) ? prop.Name : $"{prefix}.{prop.Name}";
                    Flatten(prop.Value, nextKey, output);
                }
                break;

            case JsonValueKind.String:
                if (prefix != null) output[prefix] = element.GetString() ?? string.Empty;
                break;

            case JsonValueKind.Number:
            case JsonValueKind.True:
            case JsonValueKind.False:
                if (prefix != null) output[prefix] = element.ToString();
                break;

            // Arrays and null are ignored — we only support flat string maps.
            default:
                break;
        }
    }
}
