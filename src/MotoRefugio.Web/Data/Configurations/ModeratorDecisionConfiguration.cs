using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

// SubjectPublicId has no foreign key on purpose: the decision outlives the account (FR-010, FR-058).
public class ModeratorDecisionConfiguration : IEntityTypeConfiguration<ModeratorDecision>
{
    public void Configure(EntityTypeBuilder<ModeratorDecision> builder)
    {
        builder.HasKey(d => d.Id);
        builder.Property(d => d.Action).IsRequired();
        builder.Property(d => d.TargetLabel).IsRequired();
        builder.HasIndex(d => d.DecidedAt);
        builder.ToTable(t =>
        {
            t.HasCheckConstraint(
                "ck_moderator_decision_action",
                "action IN ('approve', 'reject', 'remove_listing', 'remove_reference', 'delete_user', 'switch_open', 'switch_close')");
            t.HasCheckConstraint(
                "ck_moderator_decision_reason",
                "action IN ('approve', 'switch_open', 'switch_close') OR (reason IS NOT NULL AND reason ~ '[^[:space:]]')");
        });
    }
}
