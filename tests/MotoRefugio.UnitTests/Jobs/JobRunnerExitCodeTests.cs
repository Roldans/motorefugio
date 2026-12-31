using MotoRefugio.Web.Cli;
using MotoRefugio.Web.Jobs;
using Xunit;

namespace MotoRefugio.UnitTests.Jobs;

public class JobRunnerExitCodeTests
{
    private static RetentionRunResult Result(bool acquired, bool failed)
        => new(acquired, new Dictionary<int, int> { [1] = 0 }, failed);

    [Fact]
    public void FailedRuleIsNonZero()
        => Assert.Equal(CommandRunner.DatabaseError, JobRunner.ExitCodeFor(Result(true, true)));

    [Fact]
    public void CleanRunIsOk()
        => Assert.Equal(CommandRunner.Ok, JobRunner.ExitCodeFor(Result(true, false)));

    [Fact]
    public void PrintListsFailedRuleNumbersAndExceptionTypesOnStderrOnly()
    {
        var result = new RetentionRunResult(true, new Dictionary<int, int> { [9] = 3 }, true)
        {
            FailedRules = new Dictionary<int, string> { [7] = "InvalidOperationException" },
        };
        using var stdout = new StringWriter();
        using var stderr = new StringWriter();

        JobRunner.Print(result, stdout, stderr);

        Assert.Contains("rule9=3", stdout.ToString(), StringComparison.Ordinal);
        Assert.DoesNotContain("see the log", stdout.ToString(), StringComparison.Ordinal);
        Assert.Equal("Retention rule 7 failed: InvalidOperationException" + Environment.NewLine, stderr.ToString());
    }

    [Fact]
    public void SkippedRunIsOk()
        => Assert.Equal(CommandRunner.Ok, JobRunner.ExitCodeFor(Result(false, false)));
}
