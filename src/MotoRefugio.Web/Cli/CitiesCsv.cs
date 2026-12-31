using System.Globalization;
using System.Text;

namespace MotoRefugio.Web.Cli;

public sealed record CityRow(
    string RegionCode, string Country, string NameEs, string NameIt, string NameEn, bool IsOpen,
    string CityName, decimal Lat, decimal Lon);

/// <summary>Raised for an invalid cities file. The message names the line and the rule, never the row's values.</summary>
public sealed class CitiesCsvException(int line, string rule) : Exception($"line {line}: {rule}")
{
    public int Line { get; } = line;

    public string Rule { get; } = rule;
}

/// <summary>
/// Parses the reviewed <c>data/cities.csv</c>: one flat table with the region columns repeated on each city row.
/// UTF-8, an optional BOM, LF or CRLF, RFC 4180 quotes, invariant-culture numbers. The whole file is validated
/// before anything is stored.
/// </summary>
public static class CitiesCsv
{
    public const string Header = "region_code,country,name_es,name_it,name_en,is_open,city_name,lat,lon";

    private const int MaxName = 100;
    private const int MaxCode = 10;

    public static IReadOnlyList<CityRow> Parse(TextReader reader)
    {
        ArgumentNullException.ThrowIfNull(reader);
        var records = ReadRecords(reader);
        if (records.Count == 0 || !string.Join(',', records[0].Fields).Equals(Header, StringComparison.Ordinal))
        {
            throw new CitiesCsvException(1, "the header must be " + Header);
        }

        var rows = new List<CityRow>();
        var regions = new Dictionary<string, CityRow>(StringComparer.Ordinal);
        var cities = new HashSet<(string, string)>();
        foreach (var (line, fields) in records.Skip(1))
        {
            var row = ParseRow(line, fields);
            if (regions.TryGetValue(row.RegionCode, out var first))
            {
                if (first.Country != row.Country || first.NameEs != row.NameEs || first.NameIt != row.NameIt
                    || first.NameEn != row.NameEn || first.IsOpen != row.IsOpen)
                {
                    throw new CitiesCsvException(line, "the region columns differ from an earlier row of the same region");
                }
            }
            else
            {
                regions[row.RegionCode] = row;
            }

            if (!cities.Add((row.RegionCode, row.CityName)))
            {
                throw new CitiesCsvException(line, "the city is listed twice in its region");
            }

            rows.Add(row);
        }

        if (rows.Count == 0)
        {
            throw new CitiesCsvException(1, "the file has no city rows");
        }

        return rows;
    }

    private static CityRow ParseRow(int line, List<string> fields)
    {
        if (fields.Count != 9)
        {
            throw new CitiesCsvException(line, "expected 9 columns");
        }

        var code = Text(line, fields[0], MaxCode, "region_code");
        var country = fields[1].Trim();
        if (country is not ("ES" or "IT"))
        {
            throw new CitiesCsvException(line, "country must be ES or IT");
        }

        var isOpen = fields[5].Trim() switch
        {
            "true" => true,
            "false" => false,
            _ => throw new CitiesCsvException(line, "is_open must be true or false"),
        };
        return new CityRow(
            code, country,
            Text(line, fields[2], MaxName, "name_es"), Text(line, fields[3], MaxName, "name_it"),
            Text(line, fields[4], MaxName, "name_en"), isOpen,
            Text(line, fields[6], MaxName, "city_name"),
            Coordinate(line, fields[7], 90, "lat"), Coordinate(line, fields[8], 180, "lon"));
    }

    private static string Text(int line, string value, int max, string column)
    {
        var trimmed = value.Trim();
        if (trimmed.Length == 0 || trimmed.Length > max)
        {
            throw new CitiesCsvException(line, $"{column} must be 1 to {max} characters");
        }

        return trimmed;
    }

    private static decimal Coordinate(int line, string value, int limit, string column)
    {
        var text = value.Trim();
        if (!decimal.TryParse(text, NumberStyles.AllowLeadingSign | NumberStyles.AllowDecimalPoint,
                CultureInfo.InvariantCulture, out var number)
            || Math.Abs(number) > limit
            || decimal.Round(number, 4) != number)
        {
            throw new CitiesCsvException(line, $"{column} must be a number within ±{limit} with at most 4 decimals");
        }

        return decimal.Round(number, 4);
    }

    private static List<(int Line, List<string> Fields)> ReadRecords(TextReader reader)
    {
        var text = reader.ReadToEnd();
        if (text.Length > 0 && text[0] == '\uFEFF')
        {
            text = text[1..];
        }

        var records = new List<(int, List<string>)>();
        var fields = new List<string>();
        var field = new StringBuilder();
        var inQuotes = false;
        var line = 1;
        var recordLine = 1;
        var any = false;
        var afterQuote = false;

        void EndRecord()
        {
            fields.Add(field.ToString());
            field.Clear();
            if (any)
            {
                records.Add((recordLine, fields));
            }

            fields = [];
            any = false;
        }

        for (var i = 0; i < text.Length; i++)
        {
            var c = text[i];
            if (inQuotes)
            {
                if (c == '"' && i + 1 < text.Length && text[i + 1] == '"')
                {
                    field.Append('"');
                    i++;
                }
                else if (c == '"')
                {
                    inQuotes = false;
                    afterQuote = true;
                }
                else
                {
                    if (c == '\n')
                    {
                        line++;
                    }

                    field.Append(c);
                }

                continue;
            }

            if (afterQuote)
            {
                if (c is not (',' or '\r' or '\n'))
                {
                    throw new CitiesCsvException(line, "text after a closing quote");
                }

                if (c != '\r')
                {
                    afterQuote = false;
                }
            }

            switch (c)
            {
                case '"' when field.Length == 0:
                    inQuotes = true;
                    any = true;
                    break;
                case '"':
                    throw new CitiesCsvException(line, "unexpected quote inside an unquoted field");
                case ',':
                    fields.Add(field.ToString());
                    field.Clear();
                    any = true;
                    break;
                case '\r':
                    break;
                case '\n':
                    EndRecord();
                    line++;
                    recordLine = line;
                    break;
                default:
                    field.Append(c);
                    any = true;
                    break;
            }
        }

        if (inQuotes)
        {
            throw new CitiesCsvException(recordLine, "a quoted field is not closed");
        }

        EndRecord();
        return records;
    }
}
