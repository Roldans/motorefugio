using System.Globalization;
using System.Text;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata;
using Npgsql;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

using Row = IReadOnlyDictionary<string, string>;

// Every row of every table in the EF model, so a test can prove exactly what a request changed.
public sealed class TableSnapshot
{
    private const string NullMarker = "<NULL>";

    private readonly string _connectionString;
    private readonly IModel _model;
    private readonly SortedDictionary<string, SortedDictionary<string, Row>> _tables;

    private TableSnapshot(
        string connectionString, IModel model, SortedDictionary<string, SortedDictionary<string, Row>> tables)
    {
        _connectionString = connectionString;
        _model = model;
        _tables = tables;
    }

    public IReadOnlyCollection<string> TableNames => _tables.Keys;

    public static async Task<TableSnapshot> CaptureAsync(string connectionString, IModel model, CancellationToken ct)
    {
        var tables = new SortedDictionary<string, SortedDictionary<string, Row>>(StringComparer.Ordinal);
        await using var connection = new NpgsqlConnection(connectionString);
        await connection.OpenAsync(ct);
        foreach (var entity in model.GetEntityTypes())
        {
            var table = entity.GetTableName();
            if (table is null)
            {
                continue;
            }

            var schema = entity.GetSchema() ?? "public";
            var display = schema == "public" ? table : schema + "." + table;
            if (tables.ContainsKey(display))
            {
                continue;
            }

            var keyColumns = entity.FindPrimaryKey()?.Properties.Select(p => p.GetColumnName()).ToList() ?? [];
            tables[display] = await ReadTableAsync(connection, schema, table, keyColumns, ct);
        }

        return new TableSnapshot(connectionString, model, tables);
    }

    public SnapshotDiff Diff(TableSnapshot after)
    {
        var diffs = new List<TableDiff>();
        foreach (var table in _tables.Keys.Union(after._tables.Keys, StringComparer.Ordinal).Order(StringComparer.Ordinal))
        {
            var before = _tables.GetValueOrDefault(table) ?? [];
            var now = after._tables.GetValueOrDefault(table) ?? [];
            var added = now.Keys.Where(k => !before.ContainsKey(k)).ToList();
            var removed = before.Keys.Where(k => !now.ContainsKey(k)).ToList();
            var changed = new List<CellChange>();
            foreach (var key in before.Keys.Where(now.ContainsKey))
            {
                foreach (var column in before[key].Keys.Union(now[key].Keys, StringComparer.Ordinal).Order(StringComparer.Ordinal))
                {
                    var oldValue = before[key].GetValueOrDefault(column);
                    var newValue = now[key].GetValueOrDefault(column);
                    if (!string.Equals(oldValue, newValue, StringComparison.Ordinal))
                    {
                        changed.Add(new CellChange(key, column, oldValue, newValue));
                    }
                }
            }

            if (added.Count + removed.Count + changed.Count > 0)
            {
                diffs.Add(new TableDiff(table, added, removed, changed));
            }
        }

        return new SnapshotDiff(diffs);
    }

    public async Task AssertNoChangesAsync(CancellationToken ct, params string[] ignoreTables)
    {
        var after = await CaptureAsync(_connectionString, _model, ct);
        var diff = Diff(after).Without(ignoreTables);
        Assert.True(diff.IsEmpty, diff.ToString());
    }

    private static async Task<SortedDictionary<string, Row>> ReadTableAsync(
        NpgsqlConnection connection, string schema, string table, List<string> keyColumns, CancellationToken ct)
    {
        var rows = new SortedDictionary<string, Row>(StringComparer.Ordinal);
        var sql = $"SELECT * FROM {TemplateDatabase.Quote(schema)}.{TemplateDatabase.Quote(table)}";
        await using var command = new NpgsqlCommand(sql, connection);
        await using var reader = await command.ExecuteReaderAsync(ct);
        while (await reader.ReadAsync(ct))
        {
            var row = new Dictionary<string, string>(StringComparer.Ordinal);
            for (var i = 0; i < reader.FieldCount; i++)
            {
                row[reader.GetName(i)] = Format(reader.GetValue(i));
            }

            var key = keyColumns.Count > 0
                ? string.Join("|", keyColumns.Select(c => c + "=" + row[c]))
                : string.Join("|", row.OrderBy(p => p.Key, StringComparer.Ordinal).Select(p => p.Key + "=" + p.Value));
            var unique = key;
            for (var n = 2; rows.ContainsKey(unique); n++)
            {
                unique = key + "#" + n.ToString(CultureInfo.InvariantCulture);
            }

            rows[unique] = row;
        }

        return rows;
    }

    private static string Format(object value) => value switch
    {
        DBNull => NullMarker,
        byte[] bytes => Convert.ToHexString(bytes),
        string text => text,
        Array array => "{" + string.Join(",", array.Cast<object?>().Select(v => Format(v ?? DBNull.Value))) + "}",
        IFormattable formattable => formattable.ToString(null, CultureInfo.InvariantCulture),
        _ => Convert.ToString(value, CultureInfo.InvariantCulture) ?? NullMarker,
    };
}

public sealed record CellChange(string Row, string Column, string? Old, string? New);

public sealed record TableDiff(
    string Table, IReadOnlyList<string> Added, IReadOnlyList<string> Removed, IReadOnlyList<CellChange> Changed);

public sealed class SnapshotDiff(IReadOnlyList<TableDiff> tables)
{
    public IReadOnlyList<TableDiff> Tables { get; } = tables;

    public bool IsEmpty => Tables.Count == 0;

    public TableDiff? For(string table) => Tables.FirstOrDefault(t => t.Table == table);

    public SnapshotDiff Without(IEnumerable<string> ignoreTables)
    {
        var ignored = new HashSet<string>(ignoreTables, StringComparer.Ordinal);
        return new SnapshotDiff(Tables.Where(t => !ignored.Contains(t.Table)).ToList());
    }

    public override string ToString()
    {
        if (IsEmpty)
        {
            return "No table changes.";
        }

        var text = new StringBuilder("Table changes:");
        foreach (var table in Tables)
        {
            text.AppendLine().Append("  ").Append(table.Table).Append(':');
            foreach (var row in table.Added)
            {
                text.AppendLine().Append("    added   ").Append(row);
            }

            foreach (var row in table.Removed)
            {
                text.AppendLine().Append("    removed ").Append(row);
            }

            foreach (var cell in table.Changed)
            {
                text.AppendLine().Append("    changed ").Append(cell.Row).Append(" column ").Append(cell.Column)
                    .Append(": ").Append(cell.Old).Append(" -> ").Append(cell.New);
            }
        }

        return text.ToString();
    }
}
