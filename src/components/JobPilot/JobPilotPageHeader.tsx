type Props = {
  eyebrow: string;
  title: string;
  description: string;
};

export default function JobPilotPageHeader({
  eyebrow,
  title,
  description,
}: Props) {
  return (
    <header className="jp-page-header">
      <div>
        <div className="jp-eyebrow">{eyebrow}</div>

        <h1>{title}</h1>

        <p>{description}</p>
      </div>
    </header>
  );
}
