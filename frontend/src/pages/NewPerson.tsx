import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { Icon } from "../components/icons";
import { Screen } from "../components/Layout";
import { PersonForm, type PersonValues } from "../components/PersonForm";
import { useToast } from "../components/toast";
import { BackLink, LoadError, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { firstName } from "../lib/format";
import { useConfig, useRefresh } from "../lib/queries";
import type { Person } from "../lib/types";

/** Shared by adding and editing: the title, and who can see what you type. */
export function PersonFormHeader({ title }: { title: string }) {
  return (
    <header className="flex flex-col gap-1.5">
      <h1 className="headline text-[2.5rem] break-words">{title}</h1>
      <p className="flex items-center gap-1.5 text-body text-muted"><Icon name="lock" size={15} /> Only you will see this.</p>
    </header>
  );
}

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
      toast(`${firstName(person.display_name)} is in your circle`);
      navigate(`/people/${person.id}`, { replace: true });
    },
  });

  return (
    <Screen glow="hearth" nav>
      <BackLink to="/people">People</BackLink>
      <PersonFormHeader title="Add someone" />
      {config.data ? (
        <PersonForm
          layers={config.data.layers}
          mode="create"
          submitting={create.isPending}
          error={create.error ? errorMessage(create.error) : null}
          onSubmit={(values) => create.mutate(values)}
        />
      ) : config.error ? (
        <LoadError error={config.error} onRetry={() => void config.refetch()} />
      ) : (
        <Spinner />
      )}
    </Screen>
  );
}
