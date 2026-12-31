using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Cli;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Cli;

public sealed class LoadCitiesTests(AppFactory factory) : IClassFixture<AppFactory>, IDisposable
{
    private readonly List<string> _files = [];

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    public void Dispose()
    {
        foreach (var file in _files)
        {
            File.Delete(file);
        }
    }

    private string WriteCsv(params string[] rows)
    {
        var path = Path.Combine(Path.GetTempPath(), "mr-cities-" + Guid.NewGuid().ToString("N") + ".csv");
        File.WriteAllText(path, CitiesCsv.Header + "\n" + string.Join("\n", rows) + "\n");
        _files.Add(path);
        return path;
    }

    private (int Code, string Out, string Err) Run(string path)
    {
        var config = new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?> { ["ConnectionStrings:Main"] = factory.Database.ConnectionString })
            .Build();
        using var stdout = new StringWriter();
        using var stderr = new StringWriter();
        var code = LoadCities.RunVerb(path, config, stdout, stderr);
        return (code, stdout.ToString(), stderr.ToString());
    }

    private static string Code() => "L" + Convert.ToHexString(System.Security.Cryptography.RandomNumberGenerator.GetBytes(4)).ToLowerInvariant();

    [Fact]
    public void AnUnreadablePath_ReturnsUsageWithAGenericMessage()
    {
        var path = Path.Combine(Path.GetTempPath(), "mr-missing-" + Guid.NewGuid().ToString("N"), "cities.csv");
        var r = Run(path);

        Assert.Equal(CommandRunner.Usage, r.Code);
        Assert.Equal("Invalid cities file: the file could not be read", r.Err.Trim());
        Assert.DoesNotContain("mr-missing-", r.Err);
    }

    [Fact]
    public async Task ALoad_StoresTheRegionsAndCities()
    {
        TestEnvironment.RequireDatabase();
        var code = Code();
        var r = Run(WriteCsv(
            $"{code},ES,Uno,Uno,One,true,Alpha,37.3891,-5.9845",
            $"{code},ES,Uno,Uno,One,true,Beta,36.7213,-4.4214"));

        Assert.Equal(CommandRunner.Ok, r.Code);
        Assert.Equal("Cities loaded (1 regions, 2 cities)", r.Out.Trim());
        await using var db = factory.CreateDbContext();
        var region = await db.Set<Region>().SingleAsync(x => x.Code == code, Ct);
        Assert.True(region.IsOpen);
        Assert.Equal("ES", region.Country);
        var alpha = await db.Set<City>().SingleAsync(c => c.RegionId == region.Id && c.Name == "Alpha", Ct);
        Assert.Equal(37.3891m, alpha.Lat);
        Assert.Equal(-5.9845m, alpha.Lon);
        Assert.Equal(2, await db.Set<City>().CountAsync(c => c.RegionId == region.Id, Ct));
    }

    [Fact]
    public async Task ARerun_AddsNothingAndUpdatesChangedValues()
    {
        TestEnvironment.RequireDatabase();
        var code = Code();
        Assert.Equal(CommandRunner.Ok, Run(WriteCsv($"{code},IT,Uno,Uno,One,true,Alpha,10.0000,10.0000")).Code);
        long regionId;
        long cityId;
        await using (var db = factory.CreateDbContext())
        {
            regionId = (await db.Set<Region>().SingleAsync(x => x.Code == code, Ct)).Id;
            cityId = (await db.Set<City>().SingleAsync(c => c.RegionId == regionId, Ct)).Id;
        }

        var again = Run(WriteCsv($"{code},IT,Uno,Due,Three,false,Alpha,11.5000,12.2500"));

        Assert.Equal(CommandRunner.Ok, again.Code);
        await using var check = factory.CreateDbContext();
        Assert.Equal(1, await check.Set<Region>().CountAsync(x => x.Code == code, Ct));
        var region = await check.Set<Region>().SingleAsync(x => x.Id == regionId, Ct);
        Assert.False(region.IsOpen);
        Assert.Equal("Three", region.NameEn);
        var city = await check.Set<City>().SingleAsync(c => c.RegionId == regionId, Ct);
        Assert.Equal(cityId, city.Id);
        Assert.Equal(11.5m, city.Lat);
        Assert.Equal(12.25m, city.Lon);
    }

    [Fact]
    public async Task AnInvalidFile_ChangesNothingAndEchoesNoRowContent()
    {
        TestEnvironment.RequireDatabase();
        var code = Code();
        var r = Run(WriteCsv(
            $"{code},ES,SECRETNAME,Uno,One,true,SECRETCITY,37.3891,-5.9845",
            $"{code},ES,SECRETNAME,Uno,One,true,Other,95,1"));

        Assert.Equal(CommandRunner.Usage, r.Code);
        Assert.Contains("Invalid cities file: line 3:", r.Err);
        Assert.DoesNotContain("SECRET", r.Err + r.Out);
        Assert.DoesNotContain(code, r.Err + r.Out);
        await using var db = factory.CreateDbContext();
        Assert.False(await db.Set<Region>().AnyAsync(x => x.Code == code, Ct));
    }

    [Fact]
    public void AMissingFile_IsAUsageErrorWithoutThePath()
    {
        TestEnvironment.RequireDatabase();
        var path = Path.Combine(Path.GetTempPath(), "mr-missing-" + Guid.NewGuid().ToString("N") + ".csv");
        var r = Run(path);
        Assert.Equal(CommandRunner.Usage, r.Code);
        Assert.DoesNotContain("mr-missing-", r.Err + r.Out);
    }

    [Fact]
    public async Task AnOverlongRegionCode_IsRejectedBeforeAnyWrite()
    {
        TestEnvironment.RequireDatabase();
        var code = Code();
        var tooLongCode = new string('Z', 11);
        var r = Run(WriteCsv(
            $"{code},ES,Uno,Uno,One,true,Alpha,1,1",
            $"{tooLongCode},ES,Uno,Uno,One,true,Alpha,1,1"));

        Assert.Equal(CommandRunner.Usage, r.Code);
        await using var db = factory.CreateDbContext();
        Assert.False(await db.Set<Region>().AnyAsync(x => x.Code == code, Ct));
    }

    [Fact]
    public async Task TheCommittedFile_Loads()
    {
        TestEnvironment.RequireDatabase();
        var dir = AppContext.BaseDirectory;
        while (dir is not null && !File.Exists(Path.Combine(dir, "data", "cities.csv")))
        {
            dir = Path.GetDirectoryName(dir);
        }

        Assert.NotNull(dir);
        var r = Run(Path.Combine(dir!, "data", "cities.csv"));

        Assert.Equal(CommandRunner.Ok, r.Code);
        Assert.Equal(string.Empty, r.Err);
        await using var db = factory.CreateDbContext();
        Assert.True(await db.Set<Region>().AnyAsync(x => x.Country == "ES" && x.IsOpen, Ct));
        Assert.True(await db.Set<Region>().AnyAsync(x => x.Country == "IT" && x.IsOpen, Ct));
        Assert.True(await db.Set<Region>().AnyAsync(x => !x.IsOpen, Ct));
        Assert.Equal(CommandRunner.Ok, Run(Path.Combine(dir!, "data", "cities.csv")).Code);
    }
}
