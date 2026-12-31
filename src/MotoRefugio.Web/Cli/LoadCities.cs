using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Cli;

/// <summary>
/// The load-cities CLI verb: loads the reviewed regions and cities CSV. The whole file is validated first, then
/// stored in one transaction. Regions match on Code and cities on (region, name), so a re-run adds nothing twice and
/// updates what changed. Cities missing from the file are left alone: a listing may point at them.
/// </summary>
public static class LoadCities
{
    public static int RunVerb(string csvPath, IConfiguration config, TextWriter stdout, TextWriter stderr)
    {
        ArgumentNullException.ThrowIfNull(config);
        ArgumentNullException.ThrowIfNull(stdout);
        ArgumentNullException.ThrowIfNull(stderr);
        var connectionString = config.GetConnectionString("Main");
        if (string.IsNullOrWhiteSpace(connectionString))
        {
            stderr.WriteLine("ConnectionStrings:Main is required.");
            return CommandRunner.ConfigInvalid;
        }

        IReadOnlyList<CityRow> rows;
        try
        {
            using var reader = new StreamReader(csvPath, System.Text.Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
            rows = CitiesCsv.Parse(reader);
        }
        catch (CitiesCsvException ex)
        {
            stderr.WriteLine("Invalid cities file: " + ex.Message);
            return CommandRunner.Usage;
        }
        catch (Exception)
        {
            stderr.WriteLine("Invalid cities file: the file could not be read");
            return CommandRunner.Usage;
        }

        try
        {
            using var db = new AppDbContext(new DbContextOptionsBuilder<AppDbContext>().UseNpgsql(connectionString).Options);
            var (regions, cities) = Upsert(db, rows);
            stdout.WriteLine($"Cities loaded ({regions} regions, {cities} cities)");
            return CommandRunner.Ok;
        }
        catch (Exception ex)
        {
            // Only the type: provider messages can echo the connection string or a row.
            stderr.WriteLine("Loading the cities failed: " + ex.GetType().Name);
            return CommandRunner.DatabaseError;
        }
    }

    private static (int Regions, int Cities) Upsert(AppDbContext db, IReadOnlyList<CityRow> rows)
    {
        using var transaction = db.Database.BeginTransaction();
        var regionsByCode = db.Set<Region>().ToDictionary(r => r.Code, StringComparer.Ordinal);
        foreach (var row in rows.DistinctBy(r => r.RegionCode))
        {
            if (!regionsByCode.TryGetValue(row.RegionCode, out var region))
            {
                region = new Region { Code = row.RegionCode };
                db.Add(region);
                regionsByCode[row.RegionCode] = region;
            }

            region.Country = row.Country;
            region.NameEs = row.NameEs;
            region.NameIt = row.NameIt;
            region.NameEn = row.NameEn;
            // The CSV is the authority for Region.IsOpen; the traveller switch (T070) is a separate setting.
            region.IsOpen = row.IsOpen;
        }

        db.SaveChanges();

        var existing = db.Set<City>().ToList().ToDictionary(c => (c.RegionId, c.Name));
        foreach (var row in rows)
        {
            var regionId = regionsByCode[row.RegionCode].Id;
            if (!existing.TryGetValue((regionId, row.CityName), out var city))
            {
                city = new City { RegionId = regionId, Name = row.CityName };
                db.Add(city);
            }

            city.Lat = row.Lat;
            city.Lon = row.Lon;
        }

        db.SaveChanges();
        transaction.Commit();
        return (rows.Select(r => r.RegionCode).Distinct().Count(), rows.Count);
    }
}
