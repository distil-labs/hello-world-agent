import importlib.util
import inspect
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT_DIRECTORY = ROOT / "agent-definition"
SANDBOX_TOOLS_PATH = ROOT / "building-evals" / "test-dataset" / "tools.py"
sys.path.insert(0, str(AGENT_DIRECTORY))

import tools as agent_tools


def load_sandbox_tools():
    specification = importlib.util.spec_from_file_location("sandbox_tools", SANDBOX_TOOLS_PATH)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)

    return module


class AgentDefinitionTest(unittest.TestCase):
    def test_every_tool_schema_matches_the_agents_tool_and_its_sandbox_port(self):
        tool_schemas = json.loads((AGENT_DIRECTORY / "tool_schemas.json").read_text())
        sandbox_tools = load_sandbox_tools()

        self.assertEqual(len(tool_schemas), 10)

        for entry in tool_schemas:
            schema = entry["function"]
            agent_parameters = dict(inspect.signature(getattr(agent_tools, schema["name"])).parameters)
            sandbox_parameters = dict(inspect.signature(getattr(sandbox_tools, schema["name"])).parameters)
            sandbox_parameters.pop("_state")
            required = [name for name, parameter in agent_parameters.items() if parameter.default is inspect.Parameter.empty]

            self.assertEqual(list(agent_parameters), list(schema["parameters"]["properties"]), schema["name"])
            self.assertEqual(required, schema["parameters"]["required"], schema["name"])
            self.assertEqual(list(sandbox_parameters), list(agent_parameters), schema["name"])

    def test_the_distil_labs_job_description_holds_the_agents_prompt_and_tools(self):
        job_description = json.loads((ROOT / "building-evals" / "test-dataset" / "job_description.json").read_text())

        self.assertEqual(job_description["task_description"], (AGENT_DIRECTORY / "system_prompt.md").read_text().strip())
        self.assertEqual(job_description["tools"], json.loads((AGENT_DIRECTORY / "tool_schemas.json").read_text()))


if __name__ == "__main__":
    unittest.main()
