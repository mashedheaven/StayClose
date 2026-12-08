import { useMutation } from "@tanstack/react-query";
import { ChevronLeft } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { PersonForm, type PersonValues } from "../components/PersonForm";
import { useToast } from "../components/toast";
import { PageTitle, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { firstName } from "../lib/format";
import { useConfig, useRefresh } from "../lib/queries";
import type { Person } from "../lib/types";

export default function NewPerson() {
  const config = useConfig();
  const navigate = useNavigate();
  const refresh = useRefresh();
  const toast = useToast();
  const create = useMutation({
    mutationFn: (values: PersonValues) =>
      api.post<Person>("/api/people", {
        ...values,
        reach_kind: values.reach_kind || null,
        reach_handle: values.reach_kind ? values.reach_handle : null,
        notes: values.notes || null,
      }),
    onSuccess: (person) => {
      void refresh();
      toast(`${firstName(person.display_name)} is in your circle 🌱`);
      navigate(`/people/${person.id}`, { replace: true });
    },
  });

  if (!config.data) return <Spinner />;
  return (
    <div>
      <Link to="/people" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-muted">
        <ChevronLeft className="size-4" aria-hidden /> People
      </Link>
      <PageTitle subtitle="Only you will see this.">Add someone</PageTitle>
      <PersonForm
        layers={config.data.layers}
        mode="create"
        submitting={create.isPending}
        error={create.error ? errorMessage(create.error) : null}
        onSubmit={(values) => create.mutate(values)}
      />
    </div>
  );
}
