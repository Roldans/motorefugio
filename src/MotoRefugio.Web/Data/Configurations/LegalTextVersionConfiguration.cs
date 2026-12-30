using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class LegalTextVersionConfiguration : IEntityTypeConfiguration<LegalTextVersion>
{
    private const string DraftVersion = "draft";
    private static readonly DateOnly DraftPublishedOn = new(2026, 12, 30);

    public void Configure(EntityTypeBuilder<LegalTextVersion> builder)
    {
        builder.HasKey(v => v.Id);
        builder.Property(v => v.Document).IsRequired();
        builder.Property(v => v.Version).IsRequired();
        builder.HasIndex(v => new { v.Document, v.Version }).IsUnique();
        builder.ToTable(t => t.HasCheckConstraint(
            "ck_legal_text_version_document",
            "document IN ('privacy_notice', 'cookie_notice', 'terms', 'community_rules')"));
        builder.HasData(
            Draft(1, "privacy_notice"),
            Draft(2, "cookie_notice"),
            Draft(3, "terms"),
            Draft(4, "community_rules"));
    }

    private static LegalTextVersion Draft(long id, string document)
        => new() { Id = id, Document = document, Version = DraftVersion, PublishedOn = DraftPublishedOn };
}
