using MotoRefugio.Web.Cli;
using Xunit;

namespace MotoRefugio.UnitTests.Cli;

public class CitiesCsvTests
{
    private const string Header = CitiesCsv.Header;
    private const string Good = "R-1,ES,Uno,Uno,One,true,Alpha,37.3891,-5.9845";

    private static IReadOnlyList<CityRow> Parse(string text) => CitiesCsv.Parse(new StringReader(text));

    private static CitiesCsvException Fail(string text) => Assert.Throws<CitiesCsvException>(() => Parse(text));

    [Fact]
    public void AValidFile_ParsesWithInvariantNumbers()
    {
        var rows = Parse(Header + "\n" + Good + "\n");
        var row = Assert.Single(rows);
        Assert.Equal("R-1", row.RegionCode);
        Assert.Equal("ES", row.Country);
        Assert.True(row.IsOpen);
        Assert.Equal("Alpha", row.CityName);
        Assert.Equal(37.3891m, row.Lat);
        Assert.Equal(-5.9845m, row.Lon);
    }

    [Fact]
    public void ABom_CrLfAndNoFinalNewline_AreAccepted()
    {
        var rows = Parse("\uFEFF" + Header + "\r\n" + Good + "\r\n\r\nR-1,ES,Uno,Uno,One,true,Beta,1.5,2");
        Assert.Equal(["Alpha", "Beta"], rows.Select(r => r.CityName));
    }

    [Fact]
    public void ABlankLineBetweenRecords_IsSkipped()
    {
        var rows = Parse(Header + "\n\n" + Good + "\n\n\n");
        Assert.Single(rows);
    }

    [Fact]
    public void AQuotedEmptyFieldAlone_FailsTheColumnCountRule()
    {
        var error = Fail(Header + "\n" + Good + "\n\"\"\n");
        Assert.Equal(3, error.Line);
        Assert.Equal("expected 9 columns", error.Rule);
        Assert.Equal("line 3: expected 9 columns", error.Message);
    }

    [Fact]
    public void QuotedFields_KeepCommasAndQuotes()
    {
        var rows = Parse(Header + "\nR-1,IT,\"Uno, Due\",\"Say \"\"hi\"\"\",One,false,Alpha,0,0\n");
        Assert.Equal("Uno, Due", rows[0].NameEs);
        Assert.Equal("Say \"hi\"", rows[0].NameIt);
        Assert.False(rows[0].IsOpen);
    }

    [Fact]
    public void TheCurrentCultureDoesNotChangeNumberParsing()
    {
        var previous = System.Globalization.CultureInfo.CurrentCulture;
        try
        {
            System.Globalization.CultureInfo.CurrentCulture = new System.Globalization.CultureInfo("es-ES");
            Assert.Equal(37.3891m, Parse(Header + "\n" + Good).Single().Lat);
            Assert.Equal(2, Fail(Header + "\nR-1,ES,a,b,c,true,X,37,3891,5\n").Line);
        }
        finally
        {
            System.Globalization.CultureInfo.CurrentCulture = previous;
        }
    }

    [Theory]
    [InlineData("")]
    [InlineData("region_code,country\n")]
    [InlineData("Region_code,country,name_es,name_it,name_en,is_open,city_name,lat,lon\n")]
    public void ABadHeader_FailsOnLineOne(string text) => Assert.Equal(1, Fail(text).Line);

    [Fact]
    public void AFileWithNoCityRows_Fails() => Fail(Header + "\n");

    [Theory]
    [InlineData("R-1,ES,Uno,Uno,One,true,Alpha,37.3891", "expected 9 columns")]
    [InlineData("R-1,FR,Uno,Uno,One,true,Alpha,1,1", "country must be ES or IT")]
    [InlineData("R-1,ES,Uno,Uno,One,yes,Alpha,1,1", "is_open must be true or false")]
    [InlineData(",ES,Uno,Uno,One,true,Alpha,1,1", "region_code")]
    [InlineData("R-1,ES,Uno,Uno,One,true, ,1,1", "city_name")]
    [InlineData("R-1,ES,Uno,Uno,One,true,Alpha,91,1", "lat")]
    [InlineData("R-1,ES,Uno,Uno,One,true,Alpha,1,181", "lon")]
    [InlineData("R-1,ES,Uno,Uno,One,true,Alpha,abc,1", "lat")]
    [InlineData("R-1,ES,Uno,Uno,One,true,Alpha,1.23456,1", "lat")]
    public void ABadRow_FailsWithTheLineAndRule(string row, string ruleFragment)
    {
        var ex = Fail(Header + "\n" + Good.Replace("Alpha", "Zeta").Replace("R-1", "R-9") + "\n" + row + "\n");
        Assert.Equal(3, ex.Line);
        Assert.Contains(ruleFragment, ex.Rule);
    }

    [Fact]
    public void ErrorsNeverEchoTheRowValues()
    {
        var ex = Fail(Header + "\nR-1,ES,SECRETVALUE,Uno,One,true,SECRETCITY,95,1\n");
        Assert.DoesNotContain("SECRET", ex.Message);
    }

    [Fact]
    public void ADuplicateCityInARegion_Fails()
        => Assert.Equal(3, Fail(Header + "\n" + Good + "\n" + Good + "\n").Line);

    [Fact]
    public void AnInconsistentRegionRepeat_Fails()
        => Assert.Equal(3, Fail(Header + "\n" + Good + "\nR-1,ES,Uno,Uno,One,false,Beta,1,1\n").Line);

    [Fact]
    public void AnUnclosedQuote_Fails() => Fail(Header + "\nR-1,ES,\"Uno,Uno,One,true,Alpha,1,1\n");

    [Theory]
    [InlineData("R-1,ES,\"SECRETab\"cd,Uno,One,true,Alpha,1,1")]
    [InlineData("R-1,ES,\"\"x,Uno,One,true,Alpha,1,1")]
    public void TextAfterAClosingQuote_FailsWithoutEchoingTheValue(string row)
    {
        var ex = Fail(Header + "\n" + row + "\n");
        Assert.Equal(2, ex.Line);
        Assert.Contains("closing quote", ex.Rule);
        Assert.DoesNotContain("SECRET", ex.Message);
    }

    [Fact]
    public void TheCommittedFile_Parses()
    {
        var dir = AppContext.BaseDirectory;
        while (dir is not null && !File.Exists(Path.Combine(dir, "data", "cities.csv")))
        {
            dir = Path.GetDirectoryName(dir);
        }

        Assert.NotNull(dir);
        using var reader = new StreamReader(Path.Combine(dir!, "data", "cities.csv"));
        var rows = CitiesCsv.Parse(reader);
        Assert.Contains(rows, r => r.Country == "ES" && r.IsOpen);
        Assert.Contains(rows, r => r.Country == "IT" && r.IsOpen);
        Assert.Contains(rows, r => !r.IsOpen);
    }
}
