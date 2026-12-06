import groovy.json.JsonSlurper
import hudson.model.Node
import hudson.plugins.git.GitTool
import hudson.security.FullControlOnceLoggedInAuthorizationStrategy
import hudson.security.HudsonPrivateSecurityRealm
import hudson.slaves.DumbSlave
import hudson.slaves.JNLPLauncher
import hudson.slaves.RetentionStrategy
import jenkins.model.Jenkins
import jenkins.model.JenkinsLocationConfiguration

def instance = Jenkins.get()
instance.setNumExecutors(0)
instance.setLabelString('')
def remoteRoot = System.getenv('SCD_AGENT_ROOT')
if (!remoteRoot || !remoteRoot.startsWith('C:\\Users\\nofal\\Documents\\Codex\\')) {
    throw new IllegalStateException('Explicit project-owned Windows agent directory required')
}
def node = instance.getNode('nofal-laptop')
if (node == null) {
    node = new DumbSlave('nofal-laptop', remoteRoot, new JNLPLauncher())
    node.setNumExecutors(1)
    node.setMode(Node.Mode.EXCLUSIVE)
    node.setLabelString('nofal-laptop')
    node.setRetentionStrategy(new RetentionStrategy.Always())
    instance.addNode(node)
}
def gitTools = instance.getDescriptorByType(GitTool.DescriptorImpl)
gitTools.setInstallations([new GitTool('Default', 'git', [])] as GitTool[])
gitTools.save()
instance.save()
