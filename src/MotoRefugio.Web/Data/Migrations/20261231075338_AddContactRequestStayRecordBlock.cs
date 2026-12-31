using System;
using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

namespace MotoRefugio.Web.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddContactRequestStayRecordBlock : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "block",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    blocker_id = table.Column<long>(type: "bigint", nullable: false),
                    blocked_id = table.Column<long>(type: "bigint", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_block", x => x.id);
                    table.CheckConstraint("ck_block_not_self", "blocker_id <> blocked_id");
                    table.ForeignKey(
                        name: "fk_block_account_blocked_id",
                        column: x => x.blocked_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "fk_block_account_blocker_id",
                        column: x => x.blocker_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "contact_request",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    traveller_id = table.Column<long>(type: "bigint", nullable: false),
                    host_id = table.Column<long>(type: "bigint", nullable: false),
                    listing_id = table.Column<long>(type: "bigint", nullable: true),
                    arrival_on = table.Column<DateOnly>(type: "date", nullable: false),
                    departure_on = table.Column<DateOnly>(type: "date", nullable: false),
                    people = table.Column<short>(type: "smallint", nullable: false),
                    message = table.Column<string>(type: "character varying(500)", maxLength: 500, nullable: false),
                    state = table.Column<string>(type: "text", nullable: false),
                    sent_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    host_shares_email = table.Column<bool>(type: "boolean", nullable: false),
                    traveller_shares_email = table.Column<bool>(type: "boolean", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_contact_request", x => x.id);
                    table.CheckConstraint("ck_contact_request_dates", "departure_on > arrival_on");
                    table.CheckConstraint("ck_contact_request_people", "people BETWEEN 1 AND 5");
                    table.CheckConstraint("ck_contact_request_state", "state IN ('pending', 'accepted', 'declined', 'expired', 'withdrawn', 'cancelled')");
                    table.ForeignKey(
                        name: "fk_contact_request_account_host_id",
                        column: x => x.host_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "fk_contact_request_account_traveller_id",
                        column: x => x.traveller_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "fk_contact_request_listing_listing_id",
                        column: x => x.listing_id,
                        principalTable: "listing",
                        principalColumn: "id",
                        onDelete: ReferentialAction.SetNull);
                });

            migrationBuilder.CreateTable(
                name: "stay_record",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    host_id = table.Column<long>(type: "bigint", nullable: false),
                    traveller_id = table.Column<long>(type: "bigint", nullable: false),
                    arrival_on = table.Column<DateOnly>(type: "date", nullable: false),
                    departure_on = table.Column<DateOnly>(type: "date", nullable: false),
                    invited_on = table.Column<DateOnly>(type: "date", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_stay_record", x => x.id);
                    table.CheckConstraint("ck_stay_record_dates", "departure_on > arrival_on");
                    table.ForeignKey(
                        name: "fk_stay_record_account_host_id",
                        column: x => x.host_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "fk_stay_record_account_traveller_id",
                        column: x => x.traveller_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "ix_block_blocked_id",
                table: "block",
                column: "blocked_id");

            migrationBuilder.CreateIndex(
                name: "ix_block_blocker_id_blocked_id",
                table: "block",
                columns: new[] { "blocker_id", "blocked_id" },
                unique: true);

            migrationBuilder.CreateIndex(
                name: "ix_contact_request_host_id",
                table: "contact_request",
                column: "host_id");

            migrationBuilder.CreateIndex(
                name: "ix_contact_request_listing_id",
                table: "contact_request",
                column: "listing_id");

            migrationBuilder.CreateIndex(
                name: "ix_contact_request_traveller_id",
                table: "contact_request",
                column: "traveller_id");

            migrationBuilder.CreateIndex(
                name: "ix_stay_record_host_id",
                table: "stay_record",
                column: "host_id");

            migrationBuilder.CreateIndex(
                name: "ix_stay_record_traveller_id",
                table: "stay_record",
                column: "traveller_id");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "block");

            migrationBuilder.DropTable(
                name: "contact_request");

            migrationBuilder.DropTable(
                name: "stay_record");
        }
    }
}
